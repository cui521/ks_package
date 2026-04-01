import os
import json

def write_text(data: str, path: str):
    dirname = os.path.dirname(path)
    if not os.path.exists(dirname):
        os.makedirs(dirname)

    with open(path, "w", encoding="utf-8") as text_file:
        text_file.write(data)

def read_text(path: str, default="") -> str:
    if not os.path.exists(path):
        return default

    with open(path, "r", encoding="utf-8") as text_file:
        text = text_file.read()
        return text

def write_dict(data: dict, path: str):
    dirname = os.path.dirname(path)
    if not os.path.exists(dirname):
        os.makedirs(dirname)

    with open(path, "w", encoding="utf-8") as json_file:
        json_str = json.dumps(data, ensure_ascii=False, indent=4)
        json_file.write(json_str)

def read_dict(path: str, default={}) -> dict:
    if not os.path.exists(path):
        return default
    
    with open(path, "r", encoding="utf-8") as json_file:
        json_str = json_file.read()
        data = json.loads(json_str)
        return data

def get_value_by_path(data: dict, path: list[str]):
    cur_value = data
    for key in path:
        if isinstance(cur_value, dict):
            cur_value = cur_value.get(key, None)
        else:
            return cur_value
    return cur_value