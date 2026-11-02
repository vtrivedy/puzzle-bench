def grade(answer,key):
    return {"reward":float(answer.get("locations")==key["locations"])}
