"""Reproduce frozen masters from originals using recorded crops and hashes.

python scripts/prepare_sources.py --manifest sources/sources.json
Add --download to fetch a missing original from its recorded public source URL.
No source is ever upscaled. Existing matching masters are left unchanged.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import urllib.request
from PIL import Image


def digest(data):return hashlib.sha256(data).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--download',action='store_true')
    args=parser.parse_args();root=args.manifest.parent
    for rec in json.loads(args.manifest.read_text())['sources']:
        original=root/'originals'/f"met-{rec['object_id']}.jpg"
        if not original.exists():
            if not args.download:raise FileNotFoundError(original)
            data=urllib.request.urlopen(rec['download_url'],timeout=60).read()
            if digest(data)!=rec['original_file_sha256']:raise ValueError('Downloaded source bytes changed')
            original.parent.mkdir(parents=True,exist_ok=True);original.write_bytes(data)
        if digest(original.read_bytes())!=rec['original_file_sha256']:raise ValueError('Original file hash differs')
        destination=root/rec['image']
        if destination.exists() and digest(destination.read_bytes())==rec['master_file_sha256']:
            print(rec['id'],'already matches');continue
        with Image.open(original) as opened:
            image=opened.convert('RGB').crop(rec['crop_box'])
            w,h=rec['master_dimensions']
            if image.width<w or image.height<h or image.width*h!=image.height*w:
                raise ValueError('Crop would require upscaling or aspect distortion')
            image=image.resize((w,h),Image.Resampling.LANCZOS)
        buffer=io.BytesIO();image.save(buffer,format='PNG',compress_level=6);data=buffer.getvalue()
        if digest(image.tobytes())!=rec['canonical_pixels_sha256']:
            raise ValueError('Master pixels differ from the frozen source')
        if digest(data)!=rec['master_file_sha256']:
            raise ValueError('Master pixels match, but PNG encoding differs. Use sources/Dockerfile.reproduce for byte-exact Linux reproduction.')
        destination.parent.mkdir(parents=True,exist_ok=True)
        temp=destination.with_suffix('.preparing.png');temp.write_bytes(data);os.replace(temp,destination)
        print(rec['id'],'reproduced exact master')


if __name__=='__main__':main()
