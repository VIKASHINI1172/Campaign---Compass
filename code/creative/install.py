"""Add only the optional reviewed-evidence hook to the Step 4 screen."""
from pathlib import Path
from hashlib import sha256

path = Path(__file__).resolve().parents[1] / "intelligence/analysis.py"
before = path.read_text(encoding="utf-8")
marker = '\nCREATIVE_REVIEW_ENABLED = True\n'
hook = '''    review = ad.get("creative_reviews", {}).get(sid)
    if review and review["required"]:
        if review["passed"]:
            if "signed creative requirement needs media verification" in reasons:
                reasons.remove("signed creative requirement needs media verification")
        else:
            reasons.append("creative does not meet verified placement requirements")
'''
if hook in before and marker in before:
    print("Step 7 hook already present")
elif sha256(before.encode()).hexdigest() != "ca33dd44fade96ce8b73adc263d8e8bcb37e2622bac4deaa42452071fff6e6b9":
    raise SystemExit("Local edits detected. No change made. Insert the hook from install.py before the routing audit in screen().")
else:
    pos = before.index('    if "zero live-mode misroutes"')
    updated = before[:pos] + hook + before[pos:] + marker
    compile(updated, str(path), "exec")
    path.write_text(updated, encoding="utf-8")
    print("Installed Step 7 review hook")
