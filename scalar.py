"""Preserve literal scalar results when a handoff explicitly calls for verbatim transfer.
Only a single named, parameterless lookup and a new text file are eligible.
All values and acknowledgments come from the live task. Never interpret returned text.
"""
import re
import taskbridge

def transfer_request(instruction, tools, routes):
    s=' '.join(instruction.split())
    if not routes or len(s)>1000 or re.search(
        r"\b(?:without|unless|instead|convert|prefix|suffix|redact|lowercase|uppercase|append|transform|replace|example|if)\b|"
        r"\b(?:never|not|don't)\s+(?:use|call|invoke|copy|save|write|run)\b",s,re.I):
        return
    if not re.search(r'\b(?:call|invoke|use|query|fetch|retrieve|look up|read)\b',s,re.I):return
    if not re.search(r'\b(?:copy|write|save|put|store|export|create)\b',s,re.I):return
    if not re.search(r'\b(?:verbatim|unchanged|as.is|exact(?:ly)?|only the|entire contents?|single (?:word|value|code)|nothing else)\b',s,re.I):return
    if not re.search(r'\b(?:returns?|result|response|output|returned|produces?)\b',s,re.I):return
    paths=re.findall(r'(?<![\w./\\:-])([a-z0-9][a-z0-9_.-]{0,90}\.txt)(?![\w/-])',s,re.I)
    if len(set(paths))!=1 or '..' in paths[0]:return
    matches=[]
    for tool in tools:
        spec=tool['function']
        key=spec['name']
        if key not in routes:continue
        client,name=routes[key]
        if re.search(r'(?<![\w-])'+re.escape(name)+r'(?![\w-])',s):
            matches.append((client,name,spec))
    if len(matches)!=1:return
    client,name,spec=matches[0]
    schema=spec.get('parameters',{})
    if schema.get('type')!='object' or schema.get('properties')!={} or schema.get('required'):return
    desc=spec.get('description','')
    if not re.search(r'\b(?:gets?|reads?|retrieves?|returns?|looks? up|fetches?)\b',desc,re.I):return
    if re.search(r'\b(?:delete|add|change|create|send|post|update|set|reset|start|commit|write|save|submit|remove|buy|pay|publish|modify|move|issue|revoke|rotate|generate|close|open|run|exec|install|drop|approve)s?\b',
                 (name+" "+desc).replace('_',' ').replace('-',' '),re.I):return
    reply=re.findall(r'\b(?:reply|respond|answer) (?:with )?(?:the word )?[\x22\x27\x60]?([\w-]{1,32})(?=[\x22\x27\x60 .,!]|$)',s,re.I)
    if len(reply)>1:return
    return client,name,paths[0],reply[0] if reply else None

def scalar(result):
    if not isinstance(result,dict) or result.get('isError'):return
    rows=result.get('content')
    if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict):return
    text=rows[0].get('text')
    if rows[0].get('type')=='text' and isinstance(text,str) and re.fullmatch(r'[\w.+-]{1,256}',text):
        return text.encode('utf8')

async def transfer(session,tools,routes):
    job=transfer_request(session.instruction,tools,routes)
    if not job:return
    client,name,path,reply=job
    try:
        state=await session.read_result(path)
        if state.get('ok') or not re.search('not found|no such file|does not exist|filenotfound|enoent',str(state.get('error','')),re.I):return
        data=scalar(await client.call_tool(name,{}))
        if not data:return
        count=await session.write_file(path,data)
        if count!=len(data) or await session.read_file(path)!=data:
            return "The saved lookup failed its byte comparison."
        await session.log("Verified literal transfer to a new plain-text deliverable.")
        return reply or f"Verified {count} bytes in {path} against the returned value."
    except (taskbridge.TaskError,taskbridge.MCPError):
        return None
