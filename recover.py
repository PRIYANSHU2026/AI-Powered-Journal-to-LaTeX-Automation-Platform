import json
import os
import sys

transcript_path = "/Users/priyanshutiwari/.gemini/antigravity-ide/brain/8edbc2c2-e90e-4036-8f4f-a4d6f6ed2c6f/.system_generated/logs/transcript_full.jsonl"
workspace = "/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform"

def apply_replacement(content, start_line, end_line, new_text):
    lines = content.split('\n')
    start_idx = start_line - 1
    end_idx = end_line
    return '\n'.join(lines[:start_idx] + [new_text] + lines[end_idx:])

def main():
    file_states = {}
    
    with open(transcript_path, 'r') as f:
        lines = f.readlines()
        
    for line in lines:
        try:
            step = json.loads(line)
        except:
            continue
            
        if "tool_calls" in step:
            for call in step["tool_calls"]:
                name = call.get("name")
                args = call.get("args", {})
                
                parsed_args = {}
                for k, v in args.items():
                    try:
                        parsed_args[k] = json.loads(v)
                    except:
                        parsed_args[k] = v
                
                if name in ("run_command", "default_api:run_command"):
                    cmd = parsed_args.get("CommandLine", "")
                    if "rsync" in cmd and "--delete" in cmd:
                        print("Hit rsync command, stopping playback.")
                        for filepath, content in file_states.items():
                            if filepath.startswith(workspace) and not filepath.endswith(".md"):
                                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                                with open(filepath, 'w') as out_f:
                                    out_f.write(content)
                                print(f"Recovered {filepath}")
                        return
                
                if name in ("write_to_file", "default_api:write_to_file"):
                    filepath = parsed_args.get("TargetFile")
                    if filepath and filepath.startswith(workspace):
                        file_states[filepath] = parsed_args.get("CodeContent", "")
                
                elif name in ("multi_replace_file_content", "default_api:multi_replace_file_content"):
                    filepath = parsed_args.get("TargetFile")
                    if filepath and filepath.startswith(workspace):
                        if filepath not in file_states:
                            if os.path.exists(filepath):
                                with open(filepath, 'r') as base_f:
                                    file_states[filepath] = base_f.read()
                            else:
                                file_states[filepath] = ""
                        
                        chunks = parsed_args.get("ReplacementChunks", [])
                        if isinstance(chunks, str):
                            try:
                                chunks = json.loads(chunks)
                            except:
                                chunks = []
                                
                        chunks.sort(key=lambda x: x.get("StartLine", 0), reverse=True)
                        content = file_states[filepath]
                        for chunk in chunks:
                            start = chunk.get("StartLine")
                            end = chunk.get("EndLine")
                            replacement = chunk.get("ReplacementContent", "")
                            content = apply_replacement(content, start, end, replacement)
                        file_states[filepath] = content
                        
                elif name in ("replace_file_content", "default_api:replace_file_content"):
                    filepath = parsed_args.get("TargetFile")
                    if filepath and filepath.startswith(workspace):
                        if filepath not in file_states:
                            if os.path.exists(filepath):
                                with open(filepath, 'r') as base_f:
                                    file_states[filepath] = base_f.read()
                            else:
                                file_states[filepath] = ""
                        
                        start = parsed_args.get("StartLine")
                        end = parsed_args.get("EndLine")
                        replacement = parsed_args.get("ReplacementContent", "")
                        file_states[filepath] = apply_replacement(file_states[filepath], start, end, replacement)

    print("Finished reading transcript.")
    for filepath, content in file_states.items():
        if filepath.startswith(workspace) and not filepath.endswith(".md") and not filepath.endswith("recover.py"):
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            with open(filepath, 'w') as out_f:
                out_f.write(content)
            print(f"Recovered {filepath}")

if __name__ == "__main__":
    main()
