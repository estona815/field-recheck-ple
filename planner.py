"""Select an available engineering tool by data contract; all task data arrive through taskbridge."""
import json,re,asyncio
import taskbridge
from campus import search
from step_model import serialize
async def propose(session,decide):
    if 'IFC' not in session.instruction.upper():return
    inputs=re.findall(r'[`]([\w./-]+\.json)[`]',session.instruction)
    for path in dict.fromkeys(inputs):
        if '..' in path or path.startswith('/'):continue
        try:
            view=json.loads(await session.read_file(path))
            if not isinstance(view,dict) or not {'brief_document','objective','program','site','output_schema'}<=view.keys():continue
            dest=view['protocol']['deliverable']
            if not re.fullmatch(r'(?:submission|output)/[\w-]+\.ifc',dest) or dest not in session.instruction:continue
            solutions=search(view)
            if not solutions:continue
            # A model preference may break ties between designs with different margins.
            pool=[solutions[0],min(solutions,key=lambda s:max(r['sound'] for r in s['stages'])),
                  min(solutions,key=lambda s:s['stages'][0]['cost'])]
            summary=[{'option':i,'stages':sol['stages']} for i,sol in enumerate(pool)]
            advice=await decide(json.dumps(dict(objective=view['objective'].get('minimize'),candidates=summary)))
            vote=re.search(r'\b[012]\b',advice)
            chosen=int(vote[0]) if vote else 0
            if pool[chosen]['stages'][-1]['cost']>pool[0]['stages'][-1]['cost']*1.02:chosen=0
            model=serialize(pool[chosen])
            await session.log(f'parametric site study: {len(solutions)} plans through local checks; choice {chosen}')
            await session.write_file(dest,model)
            if await session.read_file(dest)!=model:raise ValueError('STEP readback mismatch')
            return (f'Delivered {dest}. Checked {len(solutions)} parametric layouts in metres. '
                    f"Selected local estimates: {pool[chosen]['stages']}. "
                    'Access uses centerline distance. The noise check uses straight lines to equipment centroids. '
                    'Compliance with the external grader is unconfirmed.')
        except (KeyError,ValueError,TypeError,AttributeError,IndexError,taskbridge.TaskError) as err:
            await session.log(f'layout unsupported: {type(err).__name__}')
    return
