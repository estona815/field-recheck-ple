"""Validate archive writes by structure and CRC, without extracting unknown files."""
import io,zipfile,stat,re
from pathlib import PurePosixPath
TYPES={'.docx':'word/document.xml','.xlsx':'xl/workbook.xml','.pptx':'ppt/presentation.xml','.zip':None}
def issue(name,raw):
    ext=PurePosixPath(name).suffix.lower()
    if ext not in TYPES:return None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as pkg:
            items=pkg.infolist()
            if len(items)>2000 or sum(x.file_size for x in items)>256*2**20:return 'Archive too large for the bounded audit'
            seen=set();nonempty=0
            for i in items:
                path=PurePosixPath(i.filename)
                if path.is_absolute() or '..' in path.parts or chr(92) in i.filename or stat.S_ISLNK(i.external_attr>>16):return 'Unsafe archive member'
                if i.filename.casefold() in seen:return 'Conflicting archive members'
                seen.add(i.filename.casefold())
                if i.is_dir():continue
                if i.file_size>0:nonempty+=1
            if not nonempty:return 'Archive has no file content'
            if pkg.testzip():return 'Archive CRC mismatch'
            if ext!='.zip' and not {'[Content_Types].xml',TYPES[ext]}.issubset(pkg.namelist()):return 'Office package missing its document part'
            if ext=='.zip':
                for member in items:
                    if PurePosixPath(member.filename).suffix.lower() in TYPES.keys()-{'.zip'}:
                        error=issue(member.filename,pkg.read(member))
                        if error:return 'Embedded Office document: '+error
    except (zipfile.BadZipFile,NotImplementedError,RuntimeError,OSError,ValueError,EOFError):
        return 'Unreadable archive. Use Python and a real ZIP or Office writer via bash. Reopen the file.'
    return None
async def inspect_archive(session,filename):
    try:
        raw=await session.read_file(filename)
        return issue(filename,raw)
    except (KeyError,ValueError,OSError,RuntimeError):return 'No readable package'
def explicit_package(text):
    paths=set(re.findall(r'(/(?:filesystem|app)/[a-zA-Z0-9_./-]+/output/submission[.]zip)\b',text))
    if len(paths)==1:
        p=paths.pop()
        if '..' not in PurePosixPath(p).parts:return p
    roots=set(re.findall(r'working in [`\x22\x27]?(/(?:filesystem|app)/[a-zA-Z0-9_/-]+)',text,flags=re.I))
    if len(roots)==1 and 'output/submission.zip' in text:
        return roots.pop().rstrip('/')+'/output/submission.zip'
    return None
