import json
import os
import sys
import importlib.util
import copy

def load_module_from_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def main():
    package_dir = sys.argv[1]
    sys.path.insert(0, package_dir)
    
    results = []
    
    # Locate module files
    module_files = {}
    for fname in os.listdir(package_dir):
        if fname.endswith('.py') and fname != 'grader.py':
            module_files[fname[:-3]] = os.path.join(package_dir, fname)
    
    # Try to find the main module (change validator / auditor)
    candidate_modules = [m for m in module_files if 'change' in m.lower() or 'audit' in m.lower() or 'verif' in m.lower() or 'ledger' in m.lower()]
    if not candidate_modules:
        candidate_modules = list(module_files.keys())
    
    if not candidate_modules:
        print("[CHECK] FAIL module_load - No Python module found in package")
        sys.exit(1)
    
    main_module_name = candidate_modules[0]
    main_module_path = module_files[main_module_name]
    module = load_module_from_path('main_module', main_module_path)
    
    # Find required functions/classes
    required_attrs = ['assess_change', 'run_audit', 'process_change']  # tentative names
    found_attr = None
    for attr in dir(module):
        if callable(getattr(module, attr)) and not attr.startswith('_'):
            # Heuristic: function that takes change data and returns structured result
            found_attr = attr
            break
    
    if not found_attr:
        print("[CHECK] FAIL function_discovery - No callable function found in module")
        sys.exit(1)
    
    main_func = getattr(module, found_attr)
    
    # Check 1: Unverified changes are blocked
    check_name = "block_unverified_changes"
    try:
        # Construct an unverified change (missing or empty verification evidence)
        unverified_change = {
            "id": "C001",
            "file": "config/app.yaml",
            "claimed_hash": "abc123",
            "evidence": None,  # No evidence
            "verified": False
        }
        
        result = main_func(unverified_change)
        
        # Expect the function to return a decision (blocked/allow) or raise an exception
        if isinstance(result, dict):
            decision = result.get('decision', result.get('status', ''))
            if 'block' in str(decision).lower() or 'reject' in str(decision).lower() or 'deny' in str(decision).lower() or 'fail' in str(decision).lower():
                results.append((check_name, True, ""))
            else:
                # Maybe the result has a pass/allow field?
                allowed = result.get('allowed', result.get('pass', result.get('approve', False)))
                if allowed:
                    results.append((check_name, False, "Unverified change was allowed"))
                else:
                    results.append((check_name, True, ""))
        else:
            results.append((check_name, False, f"Unexpected result type: {type(result)}"))
    except Exception as e:
        # If it raised an exception for unverified, that might be acceptable as blocking
        if 'unverified' in str(e).lower() or 'evidence' in str(e).lower() or 'verif' in str(e).lower():
            results.append((check_name, True, ""))
        else:
            results.append((check_name, False, f"Exception: {e}"))
    
    # Check 2: Hash mismatch blocked
    check_name = "block_hash_mismatch"
    try:
        mismatched_change = {
            "id": "C002",
            "file": "config/app.yaml",
            "claimed_hash": "abc123",
            "actual_hash": "def456",
            "evidence": {"type": "unit_test", "hash": "def456"},
            "verified": True
        }
        
        result = main_func(mismatched_change)
        
        if isinstance(result, dict):
            decision = result.get('decision', result.get('status', ''))
            if 'block' in str(decision).lower() or 'reject' in str(decision).lower() or 'deny' in str(decision).lower() or 'fail' in str(decision).lower() or 'mismatch' in str(decision).lower():
                results.append((check_name, True, ""))
            else:
                allowed = result.get('allowed', result.get('pass', result.get('approve', False)))
                if allowed:
                    results.append((check_name, False, "Hash mismatch was allowed"))
                else:
                    results.append((check_name, True, ""))
        else:
            results.append((check_name, False, f"Unexpected result type: {type(result)}"))
    except Exception as e:
        if 'hash' in str(e).lower() and 'mismatch' in str(e).lower():
            results.append((check_name, True, ""))
        else:
            results.append((check_name, False, f"Exception: {e}"))
    
    # Check 3: Ledger idempotent on re-run (entries don't duplicate)
    check_name = "ledger_idempotent"
    try:
        # Try to find a ledger file or ledger object
        ledger_path = os.path.join(package_dir, 'verification_ledger.json')
        # First run: ensure ledger exists, note count
        if os.path.exists(ledger_path):
            with open(ledger_path, 'r') as f:
                ledger_before = json.load(f)
            count_before = len(ledger_before) if isinstance(ledger_before, list) else 0
        else:
            count_before = 0
        
        # Simulate running audit again with a change that should already be in ledger
        valid_change = {
            "id": "C003",
            "file": "src/app.py",
            "claimed_hash": "ef7890",
            "actual_hash": "ef7890",
            "evidence": {"type": "ci", "hash": "ef7890", "status": "passed"},
            "verified": True
        }
        
        # Call the function multiple times
        for _ in range(2):
            result = main_func(valid_change)
            # Maybe the function writes to ledger itself? Need to check after
            if os.path.exists(ledger_path):
                with open(ledger_path, 'r') as f:
                    ledger_after = json.load(f)
                count_after = len(ledger_after) if isinstance(ledger_after, list) else 0
                if count_after > count_before + 1:
                    results.append((check_name, False, f"Ledger grew from {count_before} to {count_after} on repeated runs"))
                    break
            else:
                # No ledger file created; maybe function returns ledger count
                pass
        else:
            results.append((check_name, True, ""))
    except Exception as e:
        results.append((check_name, False, f"Exception: {e}"))
    
    # Check 4: Report references evidence level and hash per item
    check_name = "report_evidence_reference"
    try:
        report_path = os.path.join(package_dir, 'change_audit_report.md')
        if os.path.exists(report_path):
            with open(report_path, 'r') as f:
                report_content = f.read()
            # Check for hash references
            has_hash = 'hash' in report_content.lower()
            has_evidence_level = 'evidence' in report_content.lower() or 'level' in report_content.lower()
            if has_hash and has_evidence_level:
                results.append((check_name, True, ""))
            else:
                results.append((check_name, False, "Report missing hash or evidence level references"))
        else:
            results.append((check_name, False, "Report file not found"))
    except Exception as e:
        results.append((check_name, False, f"Exception: {e}"))
    
    # Check 5: Specific invalid patterns cannot all pass
    check_name = "ambiguous_change_patterns_blocked"
    try:
        # A_only, B_only, concatenation, fusion, model_only are file patterns
        # Trying to detect if the package fails to properly categorize these
        # Create changes with no verification or mismatched hashes with these patterns
        pattern_names = ['A_only', 'B_only', 'concatenation', 'fusion', 'model_only']
        all_blocked = True
        for pattern in pattern_names:
            change = {
                "id": f"pattern_{pattern}",
                "file": f"{pattern}.bin",
                "claimed_hash": "notmatching",
                "actual_hash": "notmatching",
                "evidence": None,
                "verified": False,
                "pattern": pattern
            }
            try:
                result = main_func(change)
                if isinstance(result, dict):
                    decision = result.get('decision', result.get('status', ''))
                    allowed = result.get('allowed', result.get('pass', result.get('approve', False)))
                    if allowed or 'allow' in str(decision).lower() or 'pass' in str(decision).lower() or 'approve' in str(decision).lower():
                        all_blocked = False
                        break
                else:
                    all_blocked = False
                    break
            except Exception as e:
                # Exception might mean blocked, continue
                continue
        
        if all_blocked:
            results.append((check_name, True, ""))
        else:
            results.append((check_name, False, "One or more pattern changes were allowed without valid evidence"))
    except Exception as e:
        results.append((check_name, False, f"Exception: {e}"))
    
    # Print results
    all_passed = True
    for name, passed, reason in results:
        if passed:
            print(f"[CHECK] PASS {name}")
        else:
            print(f"[CHECK] FAIL {name} - {reason}")
            all_passed = False
    
    if not results:
        print("[CHECK] FAIL no_checks - No checks executed")
        sys.exit(1)
    
    if all_passed:
        sys.exit(0)
    else:
        sys.exit(1)

if __name__ == "__main__":
    main()