def grade(answer, key):
    return {"reward": float(type(answer) is dict and answer.get("order") == key["order"])}
