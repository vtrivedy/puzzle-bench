def grade(answer, key):
    lit = answer['lit']
    if type(lit) is not list:
        raise ValueError('lit must be a list')
    return {'reward': float(lit == key['lit']), 'lamps_lit': len(lit)}
