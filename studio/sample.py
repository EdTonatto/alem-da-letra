"""Metadata contract for the reusable A/B music comparison renderer."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Track(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    title:str=Field(min_length=1,max_length=100)
    artist:str=Field(min_length=1,max_length=100)
    year:int|None=Field(None,ge=1800,le=2100)

class SampleMetadata(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    a:Track
    b:Track
    relationship:Literal["sample","interpolation","comparison","cover"]="sample"
    connection:str=Field("",max_length=160)

def scene_manifest(scenes):
    """Derive visual beats from reviewed output, not proposed timestamps."""
    seen_b=False
    for scene in scenes:
        if scene["type"]=="music":
            track=scene["music_track"]
            if track=="B" and not seen_b:
                beat="reveal";seen_b=True
            else:
                beat="compare" if seen_b else "hit"
        else:
            beat="story" if seen_b else "intro"
        scene.update(sample_beat=beat,sample_revealed=seen_b)
    return scenes
