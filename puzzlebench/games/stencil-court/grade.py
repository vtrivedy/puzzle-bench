def grade(answer,key):
    return {'reward':float(type(answer) is list and answer==key)}
