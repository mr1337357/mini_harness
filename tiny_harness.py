from ollama import ollama
import argparse
import os
import json
from tools import ToolManager, Tool
import sys

def convert_to_ascii(input_string) -> str:
    """Convert string to bytes, remove non-ASCII bytes (emojis, special chars), decode back."""
    ascii_bytes = input_string.encode('utf-8')
    ascii_bytes = bytes(b for b in ascii_bytes if b < 128)
    return ascii_bytes.decode('utf-8', errors='ignore')

def copy_if_available(dest,src,key):
    try:
        if key in src:
            dest[key] = src[key]
    except:
        if hasattr(src,key):
            dest[key] = getattr(src,key)

def echo(instring):
    return instring

def readfile(filename,start=1,end=-1):
    if type(start) == str:
        start = int(start)
    if type(end) == str:
        end = int(end)
    with open(filename,'r') as inf:
        oval = ''
        if end == -1:
            for i in range(start-1):
                inf.readline()
            return ''.join(inf.readlines())
        for i in range(1,end):
            if i >= start:
                oval+= inf.readline()
    return oval

def linecount(filename):
    with open(filename,'r') as inf:
        count = 0
        while inf.readline():
            count += 1
    return str(count)

def replace_block(filename, start_line, end_line, new_content):
    """
    Replaces a range of lines (inclusive) in a file with new content.
    
    Args:
        filename (str): The name of the file to edit.
        start_line (int): The first line of the block to replace (1-indexed).
        end_line (int): The last line of the block to replace (1-indexed).
        new_content (str): The new text to insert in place of the block.
    """
    try:
        if isinstance(start_line, str): start_line = int(start_line)
        if isinstance(end_line, str): end_line = int(end_line)
        
        with open(filename, 'r') as f:
            lines = f.readlines()
        
        # 1-indexed to 0-indexed conversion for slicing
        start_idx = max(0, start_line - 1)
        end_idx = max(0, end_line)
        
        # Ensure new_content ends with a newline if it's meant to be a block of lines
        if new_content and not new_content.endswith('\n'):
            new_content += '\n'
            
        new_lines = new_content.splitlines(keepends=True)
        
        # Replace the specified slice
        lines[start_idx:end_idx] = new_lines
        
        with open(filename, 'w') as f:
            f.writelines(lines)
        return "Success"
    except Exception as e:
        return f"Error: {str(e)}"

def append(filename,text):
    with open(filename,'a') as inf:
        inf.write(text)

def del_line():
    pass

def file_list(path='.'):
    files = os.listdir(path)
    print(files)
    output = []
    for f in files:
        if os.path.isdir(f):
            f = f+'/'
        output.append(f)
    print(output)
    return ', '.join(output)

def main():
    """Entry point for the tiny harness CLI."""
    parser = argparse.ArgumentParser(
        description="Tiny Ollama Harness - Run Ollama completions from CLI"
    )
    
    # Config file argument (optional)
    parser.add_argument(
        "-c", "--config",
        help="Path to config file with URL, model, presets, and other settings"
    )
    
    parser.add_argument(
        "-r", "--role",
        default=None,
        help="Role name to load from config file (if config contains 'roles' section). Use -c/--config with this to select a role."
    )
    
    # Direct arguments (use if no config file or to override)
    parser.add_argument(
        "-u", "--url",
        default=None,
        help="Ollama server URL (default: http://localhost:11434)"
    )
    
    parser.add_argument(
        "-m", "--model",
        default=None,
        help="Model name to use (reads from config if not provided)"
    )
    
    parser.add_argument(
        "-a", "--action",
        choices=["complete", "chat", "embed", "list_models", "pull", "delete"],
        default="chat",
        help="Action to perform (default: complete)"
    )
    
    parser.add_argument(
        "-p", "--prompt",
        help="Prompt text for completion/chat actions"
    )
    
    parser.add_argument(
        "--messages",
        help="JSON array of messages for chat action (alternative to -p)"
    )
    
    parser.add_argument(
        "-t", "--text",
        help="Text to embed for embed action"
    )
    
    parser.add_argument(
        "-s", "--system",
        default=None,
        help="System prompt override"
    )
    
    parser.add_argument(
        "-l", "--limit",
        type=int,
        default=20,
        help="Number of models to list (for list_models)"
    )
    
    parser.add_argument(
        '-x', '--context',
        type=int,
        default=32768,
        help="Context Length"
    )
    
    args = parser.parse_args()
    
    active_config = {}
    tm = ToolManager()
    tm.register_tool('echo',Tool('echo','returns what is passed in',{'instring':'string to return'},echo))
    tm.register_tool('readfile',Tool('readfile','reads lines from a file',{'filename':'the name of the file','start':'the first line to read','end':'the last line to read'},readfile))
    tm.register_tool('linecount',Tool('linecount','counts lines in a file',{'filename':'the name of the file'},linecount))
    tm.register_tool('replaceblock',Tool('replaceblock','replaces a block of text in a file',{'filename':'the name of the file','start_line': 'the first line to be replaced','end_line':'the last line to be replaced','new_content':'the new block of text'},replace_block))
    tm.register_tool('append',Tool('append','appends text to the end of a file or creates a new file with text',{'filename':'the name of the file','text':'the text to append to the file'},append))
    tm.register_tool('file_list',Tool('file_list','lists the files in a given path',{'path':'the path to list'},file_list))
#    tm.enable_tool('echo')
#    tm.enable_tool('readfile')
#    tm.enable_tool('linecount')
#    tm.enable_tool('replaceline')
#    tm.enable_tool('append')
    
    # Load config file if provided FIRST (before creating client)
    if args.config:
        try:
            with open(args.config) as f:
                config = json.load(f)

            #copy default values to active config
            if "default" in config and isinstance(config["default"], dict):
                defaults = config["default"]
                copy_if_available(active_config,defaults,"url")
                copy_if_available(active_config,defaults,"timeout")
                copy_if_available(active_config,defaults,"model")
            
            # Check if config has roles section (nested structure)
            if "roles" in config and isinstance(config["roles"], dict):
                # Load from selected role or use first/default role
                role_name = args.role
                available_roles = list(config["roles"].keys())
                
                if role_name:
                    if role_name not in config["roles"]:
                        print(f"Warning: Role '{role_name}' not found. Available roles: {', '.join(available_roles)}")
                        if args.verbose:
                            print(f"[Config] Hint: Use one of the available role names, or omit --role to auto-select first.")
                        return 1

                    # Load from the selected role
                    role_config = config["roles"][role_name]
                    
                    copy_if_available(active_config,role_config,"url")
                    copy_if_available(active_config,role_config,"model")
                    copy_if_available(active_config,role_config,"system")
                    copy_if_available(active_config,role_config,"allowed_tools")  # list of allowed tools (empty=[] for none, None/* for all)

        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"Warning: Could not load config file {args.config}: {e}")

    for k,v in args._get_kwargs():
        if v is not None:
            copy_if_available(active_config, args, k)
    if not 'url' in active_config:
        active_config['url'] = "http://localhost:11434"
    #copy_if_available(active_config, args, "system")
    client = ollama(url=active_config["url"], model=active_config["model"])
    
    # Execute action
    action = active_config["action"]
    
    if action == "complete":
        prompt = active_config["prompt"]
        if not prompt:
            print("Error: No prompt provided for 'complete' action")
            return 1
        
        # Prepare request
        kwargs = {"prompt": prompt, "system": active_config["system"]}
        response = client.complete(**kwargs)
        print(convert_to_ascii(response))
    
    elif action == "chat":
        messages = []
        if args.messages:
            try:
                messages = json.loads(args.messages)
            except json.JSONDecodeError:
                print("Error: Invalid JSON for --messages")
                return 1
        elif args.prompt:
            messages.append({'role': 'user', 'content': args.prompt})
        # Default: no tools unless explicitly enabled via allowed_tools
        tool_list = []
        if "allowed_tools" in active_config:
            allowed_tools = active_config["allowed_tools"]
            for tool in allowed_tools:
                tm.enable_tool(tool)
        tool_list = tm.get_enabled_tools_as_dict()
        
        # Prepare request with optional temperature and system prompt
        kwargs = {"messages": messages}
        if args.system:
            kwargs["system"] = args.system
        
        kwargs["tools"] = tool_list
        kwargs["options"] = {"num_ctx": active_config['context']}
        while 1:
            response = client.chat(**kwargs)
            #print(response)
            if not "tool_calls" in response['message']:
                break
            kwargs['messages'].append(response['message'])
            print(f"\n[TOOL CALLS]")
            for tool_call in response['message']["tool_calls"]:
                func_name = tool_call.get("function", {}).get("name", "")
                args_dict = tool_call.get("function", {}).get("arguments", {})
                print(f"Calling {func_name} with: {args_dict}")
            
            # Execute tool calls and show results
                tool_obj = tm.get_enabled_tool(func_name)
                if not tool_obj:
                    kwargs['messages'].append({'role':'tool','tool_call_id':tool_call['id'],"content":"no such tool exists"})
                try:
                    result = tool_obj.function(**args_dict)
                    kwargs['messages'].append({"role":"tool","tool_call_id":tool_call['id'],"content":result})
                except TypeError as e:
                    for arg in args_dict:
                        print(arg)
                        print(tool_obj.parameters)
                        if not arg in tool_obj.parameters:
                            kwargs['messages'].append({"role":"tool","tool_call_id":tool_call['id'],"content":f"tool does not accept argument `{arg}`. Valid arguments: {tool_obj.parameters}"})
                except Exception as e:
                    print(type(e))
                    print(f"failed to call cuz {e}")
                    kwargs['messages'].append({"role":"tool","tool_call_id":tool_call['id'],"content":"call failed"})

        # Response is a dict with message content, handle it properly
        if isinstance(response, dict) and "message" in response:
            message_content = response["message"].get("content", "")
            escaped = False
            for c in convert_to_ascii(message_content):
                if not escaped:
                    if c != '\\':
                        sys.stdout.write(c)
                    else:
                        escaped = True
                else:
                    escaped = False
                    if c == 'n':
                        sys.stdout.write('\n')
                    if c == '\\':
                        sys.stdout.write('\\')
            #print(convert_to_ascii(message_content))
        else:
            # Fallback for other response types
            print(json.dumps({"response": str(response)}))
    
    elif action == "embed":
        text = args.text
        if not text:
            print("Error: No text provided for 'embed' action")
            return 1
        
        embedding = client.embed(text=text)
        print(embedding)
    
    elif action == "list_models":
        models = client.list_models()
        print(json.dumps({"models": models}))
    
    elif action == "pull":
        model_name = args.model or input("Model name to pull: ")
        success = client.pull(model_name=model_name)
        if success:
            print(f"Successfully pulled {model_name}")
            return 0
        else:
            return 1
    
    elif action == "delete":
        model_name = args.model or input("Model name to delete: ")
        success = client.delete(model_name=model_name)
        if success:
            print(f"Successfully deleted {model_name}")
            return 0
        else:
            return 1
    
    return 0


if __name__ == "__main__":
    exit(main())
