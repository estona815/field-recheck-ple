"""Write both decisions from the extracted record. This is a local engineering exercise."""
from decide import decision,verdict,next_step
def compose(q,body,h):
    a=decision(q)
    D,S,E,u=a['D'],a['S'],a['E'],a['u']
    peak,mean=q['sim'],q['simmean']
    num,inp,exp=q['uncertainties']
    leaf,cav,tot,(gauge,dia),pitch,embed=q['dimensions']
    labels={'peak':'single hot point','mean':'mean','both':'both channels'}
    def yn(x):return 'meets' if x else 'misses'
    body('Furnace test and companion calculation','Title')
    body('E119    /    Phase 1 review    /    Unstamped draft    /    Validation memo','Subtitle')
    body(verdict(a)+' '+next_step(a))
    body(f"E = S − D = {S:.2f} min − {D:g} min = {E:+.2f} min    |    E ± u_val = {E:+.0f} min ± {u:.0f} min",bold=True)
    h('Reference assembly')
    body(f"The companion file {q['run']}, test {q['test']} and certificate {q['cert']} identify the {tot} mm section used for this comparison. Two {leaf} mm siliceous concrete leaves flank a {cav} mm air space. Galvanized {gauge} ({dia} mm) truss ties cross the cavity at {pitch} mm vertical centers with {embed} mm embedment into each leaf. This comparison does not cover changes to the tested section.")
    body(f"Report {q['test']} records a {q['threshold']:g} °C rise at TC-{q['tc']} after {q['measured']:g} min and a {q['average']:g} °C mean rise after {q['later']:g} min. The earliest event determines endurance. The experimental limit was set by the {labels[a['observed']]}.")
    body(f"I subtracted the initial {q['ambient']:g} °C from each unexposed-face channel in the companion CSV. Linear interpolation inside each first rising bracket gives {peak:.2f} min at the hot point and {mean:.2f} min for the mean. The {labels[a['predicted']]} set the simulated endpoint. The draft expectation was {q['proposal']:g} min. I used the interpolated result before rounding.")
    h('Acceptance and uncertainty')
    body(f"Under the supplied validation procedure, |E| must be at most {q['percent']:g}% of D. The tolerance is {a['tolerance']:g} min and the acceptable prediction range is {D-a['tolerance']:g} to {D+a['tolerance']:g} min. Relative error is {a['signed_percent']:+.2f}%. The acceptance margin is {-a['overrun']:+.2f} min.")
    body(f"Numerical, input and experimental terms of {num:g} min, {inp:g} min and {exp:g} min combine in quadrature to ±{u:.2f} min. I retained the specified defaults. The available mesh study concerns a different fire exposure. It cannot replace this furnace estimate.")
    h('What to investigate')
    common='A shared shift is plausible.' if abs(a['peak_shift']-a['mean_shift'])<=u else 'The two channels shift differently relative to the uncertainty scale.'
    body(f"Peak and mean crossing errors are {a['peak_shift']:+.2f} min and {a['mean_shift']:+.2f} min. The mean follows the peak by {q['obs_gap']:g} min in the report and {q['sim_gap']:.2f} min in the model. {common} Review applied heating, boundary transfer, material data and cavity radiation. At each peak crossing the mean rise was {q['obs_mean']:g} °C and {q['sim_mean']:.2f} °C respectively. The corresponding local contrasts were {q['obs_excess']:g} °C and {q['sim_excess']:.2f} °C. Check mesh and tie contact separately. These differences do not identify a cause.")
    h('Proposed change to the record')
    body(f"The post-test CSV suggests {q['alt']:g} min at TC-{q['tc']}. With the mean unchanged, the hypothetical reference becomes {a['A']:g} min. Its error of {S-a['A']:+.2f} min {yn(a['conditional_passed'])} the relative criterion. The proposed CSV is separate from the signed result. Require a numbered, signed laboratory amendment that explains and supersedes the original, supported by a dated traceable calibration certificate for that channel.")
    body(f"The recorded result {yn(a['recorded_rung'])} the {q['rung']:g} min threshold. The proposed value {yn(a['conditional_rung'])} it. The existing {q['rating']:g}-hour rating remains unchanged. Only the certifier can reissue it after reviewing the revised laboratory record.")
    h('Review disposition')
    body("Keep the comparison open for reviewer sign-off. A standard furnace cannot establish survival time under moving wildfire fronts, wind and embers. Obtain an exposure-matched test with recorded flux, wind and wall response. Repeat the signed error, uncertainty and acceptance checks on corresponding events. Keep other checklist items with their assigned reviewers.")
    body(q['stamp'])
    body(f"Client summary — {next_step(a)} The signed laboratory record governs. The certificate remains unchanged. No wildfire duration is established.",bold=True)

