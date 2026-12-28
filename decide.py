"""Compare measured and simulated threshold events. No expected sign, rating or decision."""
import math
def finite(x):
    if not math.isfinite(x):raise ValueError('Non-finite input')
    return float(x)
def assessment(observation,run,proposal,uncertainties,percent,rung):
    for v in (observation,run):
        if set(v)!={'peak','mean'}:raise ValueError('Two named events required')
        if any(finite(t)<=0 for t in v.values()):raise ValueError('Nonpositive elapsed time')
    if len(uncertainties)!=3 or any(finite(x)<0 for x in uncertainties):raise ValueError('Uncertainty input')
    if min(finite(rung),finite(proposal),finite(percent))<=0:raise ValueError('Invalid limit')
    def governing(pair):
        return 'both' if pair['peak']==pair['mean'] else min(pair,key=pair.get)
    D=min(observation.values());S=min(run.values())
    E=S-D
    u=math.hypot(*uncertainties)
    tol=D*percent/100
    A=min(proposal,observation['mean'])
    def within(estimate,reference):
        from decimal import Decimal
        r=Decimal(str(reference))
        return abs(Decimal(str(estimate))-r)*100 <= Decimal(str(percent))*r
    return dict(D=D,S=S,A=A,E=E,percent=percent,observed=governing(observation),predicted=governing(run),
        u=u,tolerance=tol,passed=within(S,D),outside_uncertainty=abs(E)>u,
        overrun=abs(E)-tol,signed_percent=100*E/D,peak_shift=run['peak']-observation['peak'],
        mean_shift=run['mean']-observation['mean'],direction='overpredicts' if E>0 else 'underpredicts' if E<0 else 'matches',
        recorded_rung=D>=rung,conditional_rung=A>=rung,conditional_passed=within(S,A))
def decision(q):
    return assessment({'peak':q['measured'],'mean':q['later']},
        {'peak':q['sim'],'mean':q['simmean']},q['alt'],q['uncertainties'],q['percent'],q['rung'])
def verdict(a):
    tolerance='within' if a['passed'] else 'outside'
    resolved='exceeds' if a['outside_uncertainty'] else 'does not exceed'
    return (f"The companion calculation {a['direction']} furnace endurance. "
            f"The absolute difference is {tolerance} the specified tolerance and {resolved} the combined uncertainty.")
def next_step(a):
    if not a['passed']:return 'Withhold the validation claim. Reconcile the discrepancy before releasing performance language.'
    if a['outside_uncertainty']:return 'The acceptance limit is met. Investigate the residual error before sign-off.'
    return 'The numerical comparison is within tolerance. Refer the comparison to the reviewer for sign-off.'

