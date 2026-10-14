"""Replay evidence, source joins, legacy imports, and video coverage regressions."""
import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from PIL import Image

from jigsawbench.episode import Episode
from jigsawbench.replay import build_replay
from jigsawbench.replay_video import presentation, render_shot
from jigsawbench.session import Session

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / 'tasks/seattle-repair-016'


def load(output):
    return json.loads((output / 'replay.json').read_text())


def fixture(folder, *, task=TASK):
    """A labeled integration fixture, not a model evaluation."""
    folder = Path(folder)
    episode = Episode(Session(task / 'environment/puzzle', folder / 'agent/workspace'), folder / 'agent', profile='replay-test-fixture')
    images = episode.call('view', {'target': 'pieces', 'ids': episode.session.task['piece_ids']}, call_id='pieces')
    episode.call('view', {'target': 'board', 'cells': [0,0,1,2], 'rotate_cw':90, 'zoom':2}, call_id='crop')
    answer = json.loads((task / 'solution/answer.json').read_text())
    placements = [dict(cell, row=r, col=c) for r, line in enumerate(answer['grid']) for c, cell in enumerate(line)]
    episode.call('edit_board', {'placements': placements}, call_id='edit')
    episode.call('edit_board', {'undo':True}, call_id='undo')
    episode.call('view', {'target':'reference','zoom':99}, call_id='bad')
    episode.call('submit', {}, call_id='submit')
    episode.close()
    time = datetime.now(timezone.utc).isoformat()
    trace = {'schema_version':'ATIF-v1.8', 'agent':{'name':'replay integration fixture'},
             'steps':[{'step_id':3, 'source':'agent', 'timestamp':time, 'message':'Inspect all pieces, then compare the crop.',
                       'reasoning_content':'This is a recorded fixture summary, not hidden reasoning.',
                       'extra':{'request':{'image_sha256':[]}},
                       'tool_calls':[{'tool_call_id':'pieces','function_name':'view','arguments':{}}]},
                      {'step_id':4,'source':'agent','timestamp':time,'message':'Finished the test.',
                       'extra':{'request':{'image_sha256':[p['sha256'] for p in json.loads((folder / 'agent/events.jsonl').read_text().splitlines()[1])['content'] if p['type']=='image']},
                                'response':{'output':[{'type':'compaction','encrypted_content':'DO-NOT-EXPORT'}]}}}],
             'final_metrics':{'total_prompt_tokens':None}}
    (folder / 'agent/trajectory.json').write_text(json.dumps(trace))
    return folder


class ReplayTests(unittest.TestCase):
    def test_native_timeline_has_all_images_messages_compaction_and_exact_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = fixture(Path(temporary)/'trial')
            build_replay(root, Path(temporary)/'viewer')
            d = load(Path(temporary)/'viewer')
            rows = d['timeline']
            inspection = next(r for r in rows if r['id']=='event-1')
            self.assertEqual(len(inspection['observations']),16)
            self.assertEqual(inspection['link_evidence'],'call ID')
            self.assertEqual(d['coverage_details']['linked_calls'],1)
            self.assertTrue(any(r['kind']=='compaction' for r in rows))
            self.assertTrue(any(r.get('context_image_count')==16 for r in rows))
            self.assertIn('Finished the test.',(Path(temporary)/'viewer/replay.json').read_text())
            self.assertNotIn('DO-NOT-EXPORT',(Path(temporary)/'viewer/replay.json').read_text())
            self.assertEqual(len({r['id'] for r in rows}),len(rows))
            self.assertEqual([r['event_id'] for r in rows if r.get('event_id') is not None],list(range(len(d['events']))))

    def test_service_resolution_retains_sibling_trace_even_when_given_episode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            (root/'artifacts').mkdir()
            shutil.move(root/'agent/events.jsonl',root/'agent/journal.backup')
            service=root/'artifacts/episode'
            service.mkdir()
            for name in ('episode.json','puzzle','images','run.json'):
                source=root/'agent'/name
                if source.is_dir(): shutil.copytree(source,service/name)
                else: shutil.copyfile(source,service/name)
            shutil.copyfile(root/'agent/journal.backup',service/'events.jsonl')
            metadata=json.loads((service/'episode.json').read_text()); metadata['profile']='service-v1'
            (service/'episode.json').write_text(json.dumps(metadata))
            for i,path in enumerate((root,service)):
                build_replay(path,Path(temporary)/f'viewer{i}')
                d=load(Path(temporary)/f'viewer{i}')
                self.assertEqual(d['coverage_details']['linked_calls'],1)
                self.assertEqual(d['coverage_details']['harness']['format'],'ATIF-v1.8')

    def test_native_clock_skew_cannot_move_a_response_before_its_previous_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            path=root/'agent/trajectory.json'; trace=json.loads(path.read_text())
            old=(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
            trace['steps']=[{'step_id':3,'source':'agent','timestamp':old,'message':'First request',
                             'tool_calls':[{'tool_call_id':'pieces','function_name':'view','arguments':{}}]},
                            {'step_id':4,'source':'agent','timestamp':old,'message':'Second request',
                             'tool_calls':[{'tool_call_id':'crop','function_name':'view','arguments':{}}]}]
            path.write_text(json.dumps(trace)); out=Path(temporary)/'viewer';build_replay(root,out)
            d=load(out); rows=d['timeline']; order={r['id']:i for i,r in enumerate(rows)}
            self.assertLess(order['trace-0'],order['event-1'])
            self.assertLess(order['event-1'],order['trace-2'])
            self.assertLess(order['trace-2'],order['event-2'])
            row=next(r for r in rows if r['id']=='trace-2')
            self.assertIn('explicit call order',row['timing_evidence'])
            self.assertEqual(row['board_event_id'],1)

    def codex(self, root, records):
        sessions=root/'agent/sessions/2026/10/14'; sessions.mkdir(parents=True,exist_ok=True)
        path=sessions/'rollout-test.jsonl'
        path.write_text('\n'.join(json.dumps(r) for r in records)+'\n')
        return path

    def record(self, payload, typ='response_item'):
        return {'timestamp':datetime.now(timezone.utc).isoformat(),'type':typ,'payload':payload}

    def test_codex_original_images_cli_receipts_and_native_tools_are_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            image=BytesIO(); Image.new('RGB',(33,25),'red').save(image,format='JPEG')
            uri='data:image/jpeg;base64,'+base64.b64encode(image.getvalue()).decode()
            event=json.loads((root/'agent/events.jsonl').read_text().splitlines()[1])
            receipt=event['content'][-1]['text']
            records=[self.record({'type':'function_call','name':'exec_command','call_id':'cli','arguments':'{"cmd":"jigsaw view"}'}),
                     self.record({'type':'function_call_output','call_id':'cli','output':'Output:\n'+json.dumps({'content':[{'type':'text','text':receipt}]})}),
                     self.record({'type':'function_call','name':'view_image','call_id':'native','arguments':'{"path":"/workspace/crop.jpg"}'}),
                     self.record({'type':'function_call_output','call_id':'native','output':[{'type':'input_image','image_url':uri}]}),
                     self.record({'type':'message','role':'assistant','content':[{'type':'output_text','text':'I inspected the crop.'}]}),
                     self.record({'message':'Context reduced'},'compacted'),
                     self.record({'type':'token_count','info':{'total_token_usage':{'input_tokens':23,'output_tokens':8,'cached_input_tokens':5}}},'event_msg')]
            self.codex(root,records)
            build_replay(root,Path(temporary)/'viewer')
            d=load(Path(temporary)/'viewer')
            self.assertEqual(d['coverage_details']['harness']['format'],'Codex session JSONL')
            self.assertEqual(d['coverage_details']['linked_calls'],1)
            native=next(r for r in d['timeline'] if r.get('tool')=='view_image')
            self.assertEqual(native['observations'][0]['size'],[33,25])
            self.assertEqual(native['observations'][0]['evidence'],'image_input')
            self.assertEqual((Path(temporary)/'viewer'/native['observations'][0]['path']).read_bytes(),image.getvalue())
            self.assertTrue(any(r['kind']=='compaction' for r in d['timeline']))
            self.assertFalse(any(r.get('message')=='Finished the test.' for r in d['timeline']))
            self.assertEqual(d['coverage_details']['harness']['metrics']['total_prompt_tokens'],23)

    def test_mcp_serialized_image_output_and_meta_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            image=BytesIO(); Image.new('RGB',(8,8),'blue').save(image,format='PNG')
            result={'_meta':{'event_id':1},'content':[{'type':'image','mimeType':'image/png','data':base64.b64encode(image.getvalue()).decode()}]}
            self.codex(root,[self.record({'type':'function_call','name':'mcp__jigsaw__view','arguments':'{}','call_id':'mcp'}),self.record({'type':'mcp_tool_call_output','call_id':'mcp','output':result})])
            build_replay(root,Path(temporary)/'viewer')
            d=load(Path(temporary)/'viewer')
            self.assertEqual(d['coverage_details']['linked_calls'],1)
            row=next(r for r in d['timeline'] if r['id']=='event-1')
            self.assertEqual(row['link_evidence'],'episode receipt')
            self.assertEqual(len(row['harness']),1)
            self.assertEqual(len(row['observations']),17)
            self.assertEqual(d['summary']['returned_images'],17)

    def test_search_namespaces_summaries_and_missing_records_are_visible(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            path=self.codex(root,[self.record({'type':'tool_search_call','call_id':'search','arguments':{'query':'jigsaw'},'execution':'client'}),
                                  self.record({'type':'tool_search_output','call_id':'search','tools':[{'type':'namespace','name':'jigsaw'}]}),
                                  self.record({'type':'function_call','namespace':'jigsaw','name':'view','call_id':'view','arguments':'{}'}),
                                  self.record({'type':'function_call_output','call_id':'view','output':'unsupported call: jigsaw.view'}),
                                  self.record({'type':'reasoning','summary':[{'type':'summary_text','text':'Readable summary'}]})])
            with path.open('a') as f: f.write('{truncated\n')
            build_replay(root,Path(temporary)/'viewer'); d=load(Path(temporary)/'viewer')
            self.assertTrue(any(r['tool']=='tool_search' and r['text'] for r in d['timeline']))
            self.assertTrue(any(r.get('tool')=='jigsaw.view' and r['is_error'] for r in d['timeline']))
            self.assertTrue(any(r.get('message')=='Readable summary' for r in d['timeline']))
            self.assertTrue(d['coverage_details']['notes'])

    def test_ambiguous_call_ids_are_not_guessed_and_multiple_receipts_keep_wrapper(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            journal=root/'agent/events.jsonl'; events=[json.loads(l) for l in journal.read_text().splitlines()]
            events[2]['call_id']='pieces'
            journal.write_text('\n'.join(json.dumps(e) for e in events))
            build_replay(root,Path(temporary)/'ambiguous'); d=load(Path(temporary)/'ambiguous')
            self.assertEqual(d['coverage_details']['linked_calls'],0)
            self.assertTrue(any('more than once' in w for r in d['timeline'] for w in r['warnings']))
            self.codex(root,[self.record({'type':'function_call','name':'exec_command','call_id':'many','arguments':'{}'}),
                             self.record({'type':'function_call_output','call_id':'many','output':[{'type':'text','text':events[1]['content'][-1]['text']},{'type':'text','text':events[2]['content'][-1]['text']}]})])
            build_replay(root,Path(temporary)/'multiple'); d=load(Path(temporary)/'multiple')
            wrapper=next(r for r in d['timeline'] if r.get('call_id')=='many')
            self.assertEqual(wrapper['linked_event_ids'],[1,2])
            self.assertEqual(d['summary']['returned_images'],17)

    def test_missing_native_image_is_labeled_snapshot_and_path_cannot_escape(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial'); work=root/'artifacts/workspace'; work.mkdir(parents=True)
            Image.new('RGB',(10,10),'green').save(work/'saved.png')
            records=[]
            for i,path in enumerate(['/workspace/saved.png','/workspace/../../outside.png']):
                records += [self.record({'type':'function_call','name':'view_image','arguments':json.dumps({'path':path}),'call_id':str(i)}),self.record({'type':'function_call_output','call_id':str(i),'output':'Displayed image'})]
            self.codex(root,records); build_replay(root,Path(temporary)/'viewer'); d=load(Path(temporary)/'viewer')
            native=[r for r in d['timeline'] if r.get('tool')=='view_image']
            self.assertEqual(native[0]['observations'][0]['evidence'],'workspace_snapshot')
            self.assertTrue(native[0]['warnings'])
            self.assertFalse(native[1]['observations'])

    def test_symlink_and_tampered_observation_rejected_atomically(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            image=next((root/'agent/images').iterdir()); original=image.read_bytes(); image.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'hash mismatch'): build_replay(root,Path(temporary)/'bad')
            self.assertFalse((Path(temporary)/'bad').exists())
            image.write_bytes(original)
            trace=root/'agent/trajectory.json'; trace.unlink(); trace.symlink_to(ROOT/'pyproject.toml')
            with self.assertRaisesRegex(ValueError,'symlinks'): build_replay(root,Path(temporary)/'bad')

    def test_choice_submission_stays_visible_through_post_terminal_rejections(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'episode'; task=ROOT/'tasks/seattle-choice'
            episode=Episode(Session(task/'environment/puzzle',root/'workspace'),root)
            answer=json.loads((task/'solution/answer.json').read_text())
            episode.call('submit',answer)
            episode.call('read',{'target':'board'})
            episode.close()
            out=Path(temporary)/'viewer';build_replay(root,out,task=task);d=load(out)
            self.assertEqual(d['summary']['stop_reason'],'submitted')
            self.assertTrue(d['events'][-1]['is_error'])
            self.assertTrue(d['events'][-1]['organizer_progress']['exact_completion'])
            self.assertEqual(d['events'][1]['frame'],d['events'][-1]['frame'])
            self.assertNotEqual(d['events'][0]['frame'],d['events'][1]['frame'])

    def test_invalid_journal_and_wrong_organizer_key_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            with self.assertRaisesRegex(ValueError,'exact public inputs'):
                build_replay(root,Path(temporary)/'bad',task=ROOT/'tasks/grapes-repair-016')
            file=root/'agent/events.jsonl'; events=[json.loads(l) for l in file.read_text().splitlines()]
            events[1]['elapsed_sec']=-1; file.write_text('\n'.join(json.dumps(e) for e in events))
            with self.assertRaisesRegex(ValueError,'unordered'): build_replay(root,Path(temporary)/'bad')

    def test_all_64_images_have_video_shots_and_atomic_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial',task=ROOT/'tasks/seattle-repair-064')
            build_replay(root,Path(temporary)/'viewer',fps=2); d=load(Path(temporary)/'viewer')
            shots=[s for s in d['presentation']['shots'] if s['timeline_id']=='event-1']
            self.assertEqual(len(shots),4)
            self.assertEqual([i for s in shots for i in s['image_indices']],list(range(64)))
            for shot in shots:
                frame=render_shot(Path(temporary)/'viewer',d,shot)
                self.assertEqual(frame.size,(1600,1000))
            edits=[r for r in d['timeline'] if r['kind']=='edit']
            self.assertEqual(len(edits),2)
            self.assertTrue(edits[0]['changes'])
            self.assertEqual(edits[0]['changes'],[{'id':x['id'],'before':x['after'],'after':x['before']} for x in edits[1]['changes']])

    def test_wall_clock_never_drops_fast_events_or_images_and_holds_gaps(self):
        rows=[{'id':'a','event_id':0,'elapsed_sec':0,'observations':[]},
              {'id':'b','event_id':1,'elapsed_sec':.001,'observations':[{}]*64},
              {'id':'c','event_id':2,'elapsed_sec':10,'observations':[]}]
        plan=presentation(rows,'wall',2)
        self.assertTrue(all(s['wall'][1]>s['wall'][0] for s in plan['shots']))
        self.assertEqual(plan['rows'][1]['wall'][1]-plan['rows'][1]['wall'][0],20)
        self.assertEqual(plan['rows'][0]['wall'][1],plan['rows'][1]['wall'][0])
        self.assertEqual(plan['rows'][-1]['wall'][1],plan['wall_frames'])

    def test_video_decodes_and_frame_map_covers_every_row(self):
        import imageio.v2 as imageio
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial')
            out=Path(temporary)/'viewer'; build_replay(root,out,video=True,fps=1)
            d=load(out); mapping=json.loads((out/'frames.json').read_text())
            with imageio.get_reader(out/'rollout.mp4') as reader:
                self.assertEqual(reader.count_frames(),d['presentation']['action_frames'])
            self.assertEqual(len(mapping['events']),len(d['timeline']))
            self.assertEqual(mapping['events'][-1]['end_frame_exclusive'],d['presentation']['action_frames'])

    def test_html_script_escaping_and_control_run_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=fixture(Path(temporary)/'trial'); trace=root/'agent/trajectory.json'
            value=json.loads(trace.read_text()); value['steps'][0]['message']='</script><script>alert(1)</script>'; trace.write_text(json.dumps(value))
            out=Path(temporary)/'viewer'; build_replay(root,out)
            self.assertNotIn('</script>',(out/'replay-data.js').read_text())
            self.assertIn('</script>',(out/'replay.json').read_text())
            trace.unlink(); build_replay(root,Path(temporary)/'no-trace')
            self.assertTrue(load(Path(temporary)/'no-trace')['coverage_details']['notes'])
            self.assertEqual(len(load(Path(temporary)/'no-trace')['timeline']),len(load(Path(temporary)/'no-trace')['events']))

    def test_legacy_transcript_is_retained_without_inventing_intermediate_boards(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'trial'; work=root/'artifacts/workspace'; work.mkdir(parents=True)
            shutil.copytree(TASK/'environment/puzzle',work/'puzzle'); shutil.copyfile(TASK/'solution/answer.json',work/'answer.json')
            self.codex(root,[self.record({'type':'function_call','name':'exec_command','call_id':'shell','arguments':'{"cmd":"python solve.py"}'}),self.record({'type':'function_call_output','call_id':'shell','output':'Done'})])
            build_replay(root,Path(temporary)/'viewer'); d=load(Path(temporary)/'viewer')
            self.assertFalse(d['coverage_details']['journal'])
            self.assertTrue(any(r['kind']=='harness' for r in d['timeline']))
            self.assertIn('Final files only',d['coverage'])


if __name__=='__main__':
    unittest.main()
