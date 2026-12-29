"""Strict per-skill output schemas; local validators still enforce editorial rules."""
def obj(**fields):
    return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}

def arr(items):
    return {"type":"array","items":items}

def typ(name):
    return {"type":name}

def nullable(name):
    return {"type":[name,"null"]}

def enum(*values):
    return {"type":"string","enum":list(values)}

S=typ("string")
I=typ("integer")
N=typ("number")
URL=nullable("string")

def voice_schema():
    return arr(obj(text=S,emotion=S,speed=N,expressiveness=N,pitch_shift=N,pitch_variance=N,pause_after_ms=I,tag={"type":["string","null"],"enum":["excited","sad","whispers",None]}))

def format_for(kind):
    common=dict(title=S,description=S,voice_direction=voice_schema())
    if kind in ("meaning","sample"):
        common.update(script=S,narration=S,tracks=arr(obj(title=S,artist=S,year=nullable("integer"),youtube_url=URL)))
        if kind=="sample":
            common.update(relationship=enum("sample","interpolation","comparison","cover"),connection=S)
    elif kind=="quiz":
        music=obj(title=S,artist=S,version=S,section=S,seconds=N,youtube_url=URL)
        q=obj(question=S,options=arr(S),correct_index=I,difficulty=S,music=music,answer_voice=S,answer_seconds=N)
        common["kit"]=obj(title=S,outro=S,outro_seconds=N,questions=arr(q))
    else:
        track=obj(rank=I,track_id=S,title=S,artist=S,year=I,album=S,duration=N,anchor=S,
                  youtube_url=URL,has_music_video=nullable("boolean"),colors=arr(S))
        common["kit"]=obj(format=enum("alem-da-letra-ranking"),version=I,title=S,subtitle=S,ranking_basis=S,
                          intro_seconds=N,outro_seconds=N,cta=S,tracks=arr(track))
    return {"type":"json_schema","name":"studio_"+kind,"strict":True,"schema":obj(**common)}
