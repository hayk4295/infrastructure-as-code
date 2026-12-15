# Infrastructure as Code: Local Lab Provisioner

Provision a real directory tree from a declarative JSON spec. Designed for a repeatable local demo rather than cloud accounts or production hosts. Requires Python 3.10+ with no dependencies.

## Reproduce the example

Use a new workspace:

```text
python -c "from pathlib import Path; Path('sandbox').mkdir()"
python provision.py plan --root sandbox --spec web-lab.json
python provision.py apply --root sandbox --spec web-lab.json
python provision.py plan --root sandbox --spec web-lab.json
```

The first plan previews four creations, including an implicit parent directory. Apply writes actual configuration and HTML files. The second plan is all `no_change`. Inspect the generated HTML or open it locally in a browser. This tool does not launch a web server.

A spec declares directories and UTF-8 files beneath the already existing root. Portable relative paths are required. Matching resources are unchanged, conflicting resources block the whole preflight, and unmanaged files are never removed. Exit **0** means success, **1** means conflicts, and **2** means invalid input or an operating-system error. Apply never overwrites or deletes existing data. If a system error interrupts apply, previously created resources can remain and a rerun can finish safely. Use a root only you control; concurrent writers are out of scope.

## Exercise

Change a generated file manually and run plan again. Verify it reports a conflict rather than silently replacing your edit. Use a fresh root to compare a second desired configuration.

```text
python -m unittest discover -v
```
