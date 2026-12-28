"""Unsigned decision memorandum for the verified landscape review set."""
from gates import *
from docx import Document
from docx.shared import Pt,Inches,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_TAB_ALIGNMENT
from zipfile import ZipFile
def render(q,target,priority):
    doc=Document()
    sec=doc.sections[0]
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.left_margin=sec.right_margin=Inches(.83)
    sec.top_margin=Inches(.85);sec.bottom_margin=Inches(.82)
    sec.header_distance=sec.footer_distance=Inches(.38)
    black='172E36';teal='00665F';grey='425963'
    style=doc.styles['Normal'];style.font.name='Arial';style.font.size=Pt(11)
    style.font.color.rgb=RGBColor.from_string(black)
    pf=style.paragraph_format
    pf.line_spacing=1.15;pf.space_after=Pt(7);pf.space_before=Pt(0)
    for k in ('asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme'):
        style.element.get_or_add_rPr().rFonts.attrib.pop(qn('w:'+k),None)
    def run(p,s,size=11,bold=False,color=black):
        r=p.add_run(str(s));r.font.name='Arial';r.font.size=Pt(size);r.bold=bold;r.font.color.rgb=RGBColor.from_string(color)
        return r
    def note(s):
        p=doc.add_paragraph();run(p,s,9,False,grey);p.paragraph_format.space_before=Pt(3)
    def h(s,main=False):
        p=doc.add_paragraph();p.paragraph_format.keep_with_next=True
        p.paragraph_format.space_before=Pt(4 if main else 5)
        run(p,s,19 if main else 13,True,black if main else teal)
    def row(p,a,b):
        p.paragraph_format.tab_stops.add_tab_stop(Inches(6.82),WD_TAB_ALIGNMENT.RIGHT)
        run(p,a,9,True,teal);run(p,'     /     '+b,9,True,grey)
    def grid(headers,items,widths):
        t=doc.add_table(rows=0,cols=len(widths));t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
        for w,c in zip(widths,t.columns):c.width=Inches(w)
        for j,line in enumerate([headers]+items):
            cells=t.add_row().cells
            for c,text,w in zip(cells,line,widths):
                c.width=Inches(w);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                sh=OxmlElement('w:shd');sh.set(qn('w:fill'),teal if j==0 else ('E6F1EE' if j%2 else 'F3F7F6'))
                c._tc.get_or_add_tcPr().append(sh)
                p=c.paragraphs[0]
                p.paragraph_format.space_before=Pt(3);p.paragraph_format.space_after=Pt(3)
                run(p,text,10,j==0 or c==cells[0],'FFFFFF' if j==0 else black)
    row(sec.header.paragraphs[0],'DESERT SAGE RANCH   /   PHASE 3',q['case']+'      •      '+q['date'])
    ft=sec.footer.paragraphs[0]
    row(ft,'PROJECT MEMORANDUM    /    UNSIGNED DRAFT','PLANNING REVIEW     ')
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');ft._p.append(field)
    b=doc.add_paragraph
    h('Landscape revision / Do not promise the date',True)
    p=b();run(p,'To    ',10,True,teal);run(p,q['recipient']+'   /   '+q['client'],11,True)
    p=b();run(p,'From    ',10,True,teal);run(p,q['manager']+'   /   Sundial Engineering & Survey',11)
    b(f"Please authorize design work now and keep {q['deadline']} as a coordination target only. I cannot commit to returning a complete package to Yeoman by then. Public Works comment L-4 changes the street planting by {q['delta']:,} trees. The park also has an unresolved turf classification. A drafting correction alone cannot close either issue.")
    check(priority in (0,1),'Unsupported priority')
    b(["First, ask for the written design-review determination. In parallel, authorize the water update and a revised park concept.", "Authorize the dry-park comparison today. In parallel, submit both concepts for a written ruling on the hearing path."][priority])
    h('Get a written scope determination')
    b(f"Condition {q['condition']} of the final tentative map approval covers significant changes to common-area landscaping and streetscape. The frontage count would rise from {q['street']} to {q['minimum']}. The proposed park also departs from the earlier equipped play area. Treat both as likely significant pending written direction. A-3 flags the issue. It grants no clearance.")
    b("Send Planning a marked comparison of the approved and current sheets, limits of common areas, proposed counts, water calculations and park alternatives today. Ask for a written determination on each change, whether a separate filing is allowed, and what may be lodged while review is pending. If significant, design review requires public hearings at Enterprise TAB and the Planning Commission before staff action. The tracker’s November decision date is too late for the earlier filing cutoff.")
    h('Why the regular calendar misses the target')
    grid(['TAB hearing','Complete filing','Posting','Effect'],[
        [q['upcoming'],q['closed'],q['posting'],'Filing window closed before this memo.'],
        [q['first'],q['file_by'],q['posted'],f"{q['days_after']} days after the target, before Commission review."]],[1.18,1.35,1.1,3.16])
    note(f"Enterprise TAB calendar pp. 1, 3. File a complete application with Comprehensive Planning {q['lead']} days ahead for staff referral. Posting and public comment do not reserve a hearing. Confirm availability and the Commission date separately.")
    h('Protect the map deadline separately')
    b(f"The recorded Phases 1/2 map starts the two-year successive-map period on {q['recorded']}. The working presentation deadline is {q['present']}. The requested {q['record_goal']} recordation is a separate milestone, just {(dt(q['record_goal'])-dt(q['first'])).days} days after the next potential TAB meeting. Send the recording reference to Planning for written confirmation immediately. Have counsel confirm timing and contingency options. Late presentation risks termination of proceedings. The earlier request was premature. The project conditions allow discretionary relief on written application only after expiry. Disregard the title email’s assumed {q['title_claim']} runway.")
    note(f"Approval pp. 2–5, Conditions 14 and 25–28. Recorded map p. 5, Book {q['book']}, p. {q['page']}, instrument {q['ref']}. Extension response p. 3. County status thread and Public Works letter pp. 2, 4.")
    doc.add_page_break()
    h('What the tree revision changes',True)
    b("L-4 is the review comment. Drawing L-4 depicts the entry monument. Revise the L-2 streetscape layout and L-1 schedule together, then reconcile the L-3 park and L-4 entry counts. The typical spacing note cannot substitute for located trees.")
    segment_rows=[[k,f"{r['length']:,}",r['old'],r['needed'],'+'+str(r['gap'])] for k,r in q['segments'].items()]
    segment_rows.append(['Total',f"{q['length']:,}",q['street'],q['minimum'],'+'+str(q['delta'])])
    grid(['Street frontage','Linear ft','Shown','Required','Add'],segment_rows,[2.64,1.1,.96,1.16,.93])
    note(f"One tree per {q['spacing']} linear ft. Each segment is rounded up separately. The collector includes both sides. L-2 frontage table, Turf & Planting Tabulation, Frontage & Trees rows 6–8 and 15–21, Response Log item 12 and Public Works L-4 agree on the starting count.")
    counts=q['species']
    b(f"Only CHL {counts['CHL']}, PAR {counts['PAR']} and PBR {counts['PBR']} count toward the frontage shown. Keep the {q['entry']} entry accents and {q['interior']} park trees outside that credit. The total rises from {q['old']} to {q['new']} with those areas held constant. Verify siting at driveways, sight lines and utilities. Resolve easement permissions before counting constrained locations.")
    h('Annual water demand with the park held constant')
    grid(['Component','Calculation','Annual change or total'],[
        ['Street increase',f"{q['delta']} × {q['rate']:,} gal/tree",f"+{q['add_gal']:,} gal  /  +{q['add_af']:.3f} AF"],
        ['All trees',f"{q['new']} × {q['rate']:,} gal/tree",f"{q['gallons']:,} gal  /  {q['tree_af']:.3f} AF"],
        ['Spray turf',f"{q['turf_sf']:,} sq ft × {q['turf_rate']:g} ft",f"{q['turf_sf']*q['turf_rate']/q['ft']:.3f} AF"],
        ['Drip planting',f"{q['drip_sf']:,} sq ft × {q['drip_rate']:g} ft",f"{q['drip_sf']*q['drip_rate']/q['ft']:.3f} AF"]],[1.68,2.45,2.66])
    note(f"AF = acre-foot. Use {q['af']:,} US gallons or {q['ft']:,} cubic feet per AF. Sources are the Irrigation Demand Worksheet, Inputs & Rates, Spray Turf, Drip Planting, Trees and SUMMARY, plus the Phase 3 Water Budget, Hydrozones and Totals.")
    b(f"The issued summary shows {q['display']:.2f} AF/yr. Its displayed components are rounded. Adding the tree increment to that figure gives {q['display']+q['add_af']:.2f} AF/yr. Rebuilding from quantities gives {q['old_af']:.4f} before and {q['new_af']:.4f} after. The current tree line is {q['old_gal']:,} gal/yr. Carry full precision in both files. This is a tree-only sensitivity, pending the park decision.")
    b(f"If all park turf became planting at the existing drip rate, demand would be about {q['replace_af']:.2f} AF/yr with other areas unchanged. Verify the replacement design, station loads, meter and service assumptions before issuing an annual total. Account for changes in emitter capacity, establishment rates and irrigated area. No alternative has been approved.")
    doc.add_page_break()
    h('Release conditions for the complete set',True)
    h('Resolve the park discrepancy first')
    b(f"The tabulation describes play use. L-3 instead shows a {q['turf_sf']:,} sq ft open lawn, perimeter path and shaded benches. I found no marked play enclosure with installed equipment on the current sheets. The earlier approved plan shows {q['prior_turf']:,} sq ft inside an equipped play area. That earlier use does not establish the status of the new lawn. Confirm the Parcel A / civil Parcel D cross-reference on the exhibits.")
    b(f"The L-1 exemption note and counsel’s subdivision argument under AB 356 conflict with the supplied SNWA {q['bulletin']} bulletin. Individual residential lots and HOA common ground have different treatment. The park designation and curb setback address siting. They do not establish a functional use. Treat the full current lawn as nonfunctional for planning unless the water authority confirms qualifying evidence.")
    b(f"Direct the landscape architect to price and draw a dry alternative now. If play turf is retained, delineate the qualifying area, show operable play equipment and demonstrate installation by {q['limit']}. Show the exact play boundary and a slide, swings and climbing equipment. Tabulate qualifying and remaining areas separately. Convert the balance by the deadline. A future promise or waiver request leaves the issue open. Obtain written agency and counsel review before relying on any exception.")
    note("Compare L-1 and L-3 with the earlier approved play detail p. 9 and Common Area Areas rows 5 and 11. See the compliance bulletin §§2–3.1 and p. 4, HOA letter p. 2, and review items L-2 and L-3. Invite HOA input before filing. Planned public comment cannot grant design clearance.")
    h('Owners and control dates')
    a=q['actions']
    grid(['By','Action to close'],[
        [a['1'],'Max to confirm the map clock in writing. Escalate any hearing conflict immediately.'],
        [a['3'],'Callaway to choose and fund the park programme and authorize a filing if required.'],
        [a['9'],'Max to record Planning’s decision or keep the hold. Reserve the next eligible review.'],
        [a['4'],'Landscape architect and counsel to replace the exemption note and resolve the classification.'],
        [q['due'],f"{q['owner']} to reconcile species and quantities, dimension setbacks and show the 10 ft turf exclusion. Seal L-1 through L-4 after review."]],[1.2,5.6])
    note("Resubmittal Tracker, Outstanding Items 1, 3, 9 and 4, Response Log L-1 through L-6. Keep the last week for QC and principal review. Release only after written clearance, resolved comments, coordinated sheets, revised demand and signature checks. If any remain open, send Yeoman a written recovery schedule.")
    b("Principal signature  ___________________________       Date  ______________")
    doc.core_properties.author='Project review'
    doc.core_properties.title='Landscape revision and release decision'
    with Path(target).open('xb') as f:doc.save(f)
    with ZipFile(target) as z:check(z.testzip() is None,'Bad archive')
if __name__=='__main__':render(collect(Path(sys.argv[1]).read_text()),sys.argv[2],int(sys.argv[3]))
