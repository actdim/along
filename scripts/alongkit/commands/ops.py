#!/usr/bin/env python3
"""
alongkit.commands.ops - Operational CLI commands: rules, budget, patch, devenv, and run runner.
[debt--split-along-exec-and-entities]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import json
import os
import shlex
import shutil
import sys
from typing import Any, Dict, List, Optional

from .. import proc, repo
from alongkit.exceptions import CommandError, ValidationError


def handle_rules_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along rules [attach|status|diff|restore]")
        print("Subcommands:")
        print("  attach [--on-conflict preserve|overwrite|diff] [--force]")
        print("                  Detect project stack and attach relevant engineering rule packs")
        print("  status [--json] Audit installed rule packs against Along global templates")
        print("  diff [rule]     Display unified diff of local rule modifications against template")
        print("  restore [rule]  Restore pristine Along template for rule (backs up modified copy)")
        return 0

    subcmd = args[0].lower()
    try:
        from alongkit import rules
    except ImportError:
        raise CommandError("alongkit.rules not found.")

    if subcmd == "attach":
        on_conflict = "preserve"
        if "--overwrite" in args or "--force" in args:
            on_conflict = "overwrite"
        elif "--diff" in args:
            on_conflict = "diff"
        elif "--strategy" in args:
            idx = args.index("--strategy")
            if idx + 1 < len(args):
                on_conflict = args[idx + 1].lower()
        elif "--on-conflict" in args:
            idx = args.index("--on-conflict")
            if idx + 1 < len(args):
                on_conflict = args[idx + 1].lower()

        rules.attach_rules(repo_root, on_conflict=on_conflict)
        return 0
    elif subcmd == "status":
        as_json = "--json" in args
        results = rules.audit_rules(repo_root)
        if as_json:
            print(json.dumps(results, indent=2))
        else:
            if not results:
                print("No rule packs configured or required.")
            else:
                print(f"Along Rule Packs Audit ({len(results)} rules):")
                for r in results:
                    status_tag = f"[{r['status'].upper()}]"
                    print(f"  {status_tag:<14} {r['rule']:<28} - {r['detail']}")
        return 0
    elif subcmd == "diff":
        target_rule = args[1] if len(args) > 1 and not args[1].startswith("-") else None
        if not target_rule:
            audits = rules.audit_rules(repo_root)
            modified = [a["rule"] for a in audits if "modified" in a["status"]]
            if not modified:
                print("No modified rule packs found.")
                return 0
            for r in modified:
                d = rules.diff_rule(repo_root, r)
                if d:
                    print(f"\n--- Diff: {r} ---")
                    print(d)
            return 0
        else:
            d = rules.diff_rule(repo_root, target_rule)
            if d:
                print(d)
            else:
                print(f"No differences found for '{target_rule}'.")
            return 0
    elif subcmd == "restore":
        target_rule = args[1] if len(args) > 1 and not args[1].startswith("-") else None
        restored = rules.restore_rule(repo_root, target_rule)
        if not restored:
            print("No rules restored (already pristine or template not found).")
        else:
            print(f"Successfully restored {len(restored)} rule pack(s): {', '.join(restored)}")
        return 0
    else:
        raise CommandError(f"Unknown rules subcommand: {subcmd}. Available: attach, status, diff, restore.")


def handle_budget_command(repo_root: str, args: List[str]):
    if "-h" in args or "--help" in args or "help" in args:
        print("Usage:")
        print("  along budget [--json] [--check]")
        print("  along budget check-prompt <file|payload> [--json] [--check] [--allow-oversized]")
        return 0
    try:
        from alongkit import budget
    except ImportError:
        raise CommandError("alongkit.budget not found.")

    sub = args[0].lower() if args else ""
    if sub == "check-prompt":
        as_json = "--json" in args
        check_mode = "--check" in args
        allow_oversized = "--allow-oversized" in args
        non_flags = [a for a in args[1:] if not a.startswith("--")]

        if non_flags and non_flags[0] != "-":
            target = non_flags[0]
            if not os.path.isabs(target) and not os.path.exists(target):
                repo_rel = os.path.join(repo_root, target)
                if os.path.exists(repo_rel):
                    target = repo_rel
        else:
            if not sys.stdin.isatty():
                target = sys.stdin.read()
            else:
                raise CommandError("Missing payload or file for check-prompt.\nUsage: along budget check-prompt <file|payload> [--json] [--check] [--allow-oversized]")

        report = budget.check_prompt(target, allow_oversized=allow_oversized)
        if as_json:
            print(json.dumps(report, indent=2))
        else:
            print(budget.format_prompt_budget_text(report))

        if check_mode and not report.get("passed", True):
            return 1
        return 0

    as_json = "--json" in args
    check_mode = "--check" in args

    report = budget.measure_context(repo_root, limits=budget.config_limits(repo_root))

    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(budget.format_budget_text(report))

    if check_mode and not report.get("all_passed", True):
        return 1
    return 0


def handle_patch_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along patch replace-func <target_file> <function_name> <replacement_code_file>")
        return 0

    subcmd = args[0].lower()
    if subcmd == "replace-func":
        if len(args) < 4:
            raise CommandError("Usage: along patch replace-func <target_file> <function_name> <replacement_code_file>")
        target_file = args[1]
        func_name = args[2]
        repl_file = args[3]

        if not os.path.isabs(target_file):
            target_file = os.path.normpath(os.path.join(repo_root, target_file))
        if not os.path.isabs(repl_file):
            repl_file = os.path.normpath(os.path.join(repo_root, repl_file))

        from alongkit import patcher
        try:
            patcher.replace_function_in_file(target_file, func_name, repl_file)
            print(f"-> [AST Patch] Successfully replaced '{func_name}' in {repo.safe_relpath(target_file, repo_root)}.")
            return 0
        except patcher.PatcherError as exc:
            raise CommandError(f"AST Patch failed: {exc}")
    else:
        raise CommandError(f"Unknown patch subcommand: '{subcmd}'. Available: replace-func")


def handle_devenv_command(repo_root: str, args: List[str]):
    from alongkit import devenv
    reinstall = "--reinstall" in args
    success, msg = devenv.setup_dev_environment(repo_root, reinstall=reinstall)
    if not success:
        raise CommandError(f"Dev environment setup failed: {msg}")
    print(f"-> {msg}")
    return 0


def handle_run_command(repo_root: Optional[str], args: List[str]):
    from alongkit.runner import RUNNER_MAP, format_usage_summary, get_runner

    runner_choices = "|".join(["antigravity", "agy"] + sorted(RUNNER_MAP.keys()))
    adapter_choices = "|".join(sorted(RUNNER_MAP.keys()))

    if not args or args[0] in ("-h", "--help", "help"):
        print(f"Usage: along run [{runner_choices}] [options] | along run <command...>")
        print(f"       python scripts/along_exec.py run [{runner_choices}] [options] | run <command...>")
        print("")
        print("Agent Runtime Runner:")
        print("  along run antigravity [--dry-run] [-i|--issue <slug>] [--run-id <id>] [--endpoint <url>] [--binary <path>]")
        print(f"  along run [{adapter_choices}] [--dry-run] [-i|--issue <slug>] [--model <model>] [--effort <level>] [--timeout <sec>]")
        print("  Supervise agent process, enforce workspace containment, and capture telemetry/handoff records.")
        print("")
        print("Lifecycle Command Proxy:")
        print("  Execute a shell command behind the Along runtime lifecycle hook and gate pipeline.")
        print("  Commands violating active protocol gates (typography, CLI safety, commit guard)")
        print("  are blocked with exit code 2 and an error message on stderr.")
        return 0

    target_subcmd = args[0].lower()
    if target_subcmd in ("antigravity", "agy"):
        sub_args = args[1:]
        dry_run = False
        issue_slug = None
        run_id = None
        endpoint = None
        binary = None
        pass_args: List[str] = []

        i = 0
        while i < len(sub_args):
            arg = sub_args[i]
            if arg in ("--dry-run", "-n"):
                dry_run = True
                i += 1
            elif arg in ("--issue", "-i") and i + 1 < len(sub_args):
                issue_slug = sub_args[i + 1]
                i += 2
            elif arg in ("--run-id",) and i + 1 < len(sub_args):
                run_id = sub_args[i + 1]
                i += 2
            elif arg in ("--endpoint", "-e") and i + 1 < len(sub_args):
                endpoint = sub_args[i + 1]
                i += 2
            elif arg in ("--binary", "-b") and i + 1 < len(sub_args):
                binary = sub_args[i + 1]
                i += 2
            elif arg == "--inference" or arg.startswith("--inference="):
                sys.stderr.write("[Along Error] runtime 'antigravity' has no custom endpoint support.\n")
                return 2
            elif arg in ("-h", "--help", "help"):
                print("Usage: along run antigravity [options] [-- <agent-args...>]")
                print("Options:")
                print("  --dry-run, -n          Preview configured environment and parameters without spawning")
                print("  -i, --issue <slug>     Bind run to specific active issue (defaults to in-progress issue)")
                print("  --run-id <id>          Explicit run ID for telemetry grouping")
                print("  -e, --endpoint <url>   OTLP telemetry collector endpoint")
                print("  -b, --binary <path>    Explicit path to Antigravity binary executable")
                return 0
            elif arg == "--":
                pass_args.extend(sub_args[i + 1:])
                break
            else:
                pass_args.append(arg)
                i += 1

        from alongkit import service_config
        from alongkit.runner import AntigravityRunner
        if not dry_run:
            try:
                resolved = service_config.OperationalDefaults(
                    runtime=target_subcmd,
                    binary=service_config.resolve_runner_binary(target_subcmd, binary_override=binary),
                )
                service_config.preflight_runtime(resolved, binary_override=binary)
            except service_config.RuntimeNotConfiguredError as exc:
                sys.stderr.write(f"[Along Runner Error] {exc}\n")
                return 1
        runner = AntigravityRunner(
            repo_root=repo_root,
            issue_slug=issue_slug,
            run_id=run_id,
            otel_endpoint=endpoint,
            binary_path=binary,
            dry_run=dry_run,
            extra_args=pass_args,
        )
        try:
            code = runner.run()
        except RuntimeError as exc:
            sys.stderr.write(f"[Along Runner Error] {exc}\n")
            return 1
        return code

    if target_subcmd in RUNNER_MAP:
        runner_cls = RUNNER_MAP[target_subcmd]
        supports_base_url = bool(getattr(runner_cls, "supports_base_url", False))
        sub_args = args[1:]
        dry_run = False
        allow_adhoc = False
        issue_slug = None
        run_id = None
        model = None
        effort = None
        timeout = None
        binary = None
        brief = "Execute assigned issue tasks."
        role = "implementer"
        base_url = None
        use_inference = False
        inference_name: Optional[str] = None
        pass_args: List[str] = []

        i = 0
        while i < len(sub_args):
            arg = sub_args[i]
            if arg in ("--dry-run", "-n"):
                dry_run = True
                i += 1
            elif arg == "--adhoc":
                allow_adhoc = True
                i += 1
            elif arg in ("--issue", "-i") and i + 1 < len(sub_args):
                issue_slug = sub_args[i + 1]
                i += 2
            elif arg in ("--run-id",) and i + 1 < len(sub_args):
                run_id = sub_args[i + 1]
                i += 2
            elif arg in ("--model", "-m") and i + 1 < len(sub_args):
                model = sub_args[i + 1]
                i += 2
            elif arg == "--effort" and i + 1 < len(sub_args):
                effort = sub_args[i + 1]
                i += 2
            elif arg.startswith("--effort="):
                effort = arg.split("=", 1)[1]
                i += 1
            elif arg in ("--timeout",) and i + 1 < len(sub_args):
                try:
                    timeout = int(sub_args[i + 1])
                except ValueError:
                    sys.stderr.write(f"[Along Error] Invalid integer for --timeout: '{sub_args[i + 1]}'\n")
                    return 1
                i += 2
            elif arg in ("--binary", "-b") and i + 1 < len(sub_args):
                binary = sub_args[i + 1]
                i += 2
            elif arg in ("--brief", "--prompt", "-p") and i + 1 < len(sub_args):
                brief = sub_args[i + 1]
                i += 2
            elif arg in ("--role", "-r") and i + 1 < len(sub_args):
                role = sub_args[i + 1]
                i += 2
            elif arg in ("--base-url",) and i + 1 < len(sub_args):
                base_url = sub_args[i + 1]
                i += 2
            elif arg == "--inference":
                use_inference = True
                if i + 1 < len(sub_args) and not sub_args[i + 1].startswith("-"):
                    inference_name = sub_args[i + 1]
                    i += 2
                else:
                    inference_name = None
                    i += 1
            elif arg.startswith("--inference="):
                use_inference = True
                inference_name = arg.split("=", 1)[1].strip() or None
                i += 1
            elif arg in ("-h", "--help", "help"):
                print(f"Usage: along run {target_subcmd} [options] [-- <extra-args...>]")
                print("Options:")
                print("  --dry-run, -n          Preview configured environment and parameters without spawning")
                print("  --adhoc                Allow running without an active issue (no session disk writes)")
                print("  -i, --issue <slug>     Bind run to specific active issue (defaults to in-progress issue)")
                print("  --run-id <id>          Explicit run ID for handoff run record")
                print("  -m, --model <name>     Model identifier override")
                print("  --effort <level>       Reasoning effort level (off, minimal, low, medium, high, xhigh, max)")
                print("  --timeout <seconds>    Process timeout in seconds")
                print("  -b, --binary <path>    Explicit path to CLI binary")
                print("  -p, --brief <text>     Brief or prompt text for headless execution")
                print("  -r, --role <name>      Role profile (scout, architect, implementer, reviewer)")
                print("  --inference [<name>]   Use host local inference endpoint from ~/.along/config.yaml")
                if supports_base_url:
                    print("  --base-url <url>       Local Ollama/vLLM base URL endpoint (OPENAI_BASE_URL)")
                return 0
            elif arg == "--":
                pass_args.extend(sub_args[i + 1:])
                break
            else:
                pass_args.append(arg)
                i += 1

        runner_kwargs: Dict[str, Any] = {
            "repo_root": repo_root,
            "issue_slug": issue_slug,
            "run_id": run_id,
            "model": model,
            "effort": effort,
            "timeout": timeout,
            "binary_path": binary,
            "dry_run": dry_run,
            "allow_adhoc": allow_adhoc,
            "extra_args": pass_args,
        }
        if use_inference and base_url:
            sys.stderr.write("[Along Error] --inference and --base-url are mutually exclusive.\n")
            return 2

        if use_inference:
            from alongkit import hostconfig, inference as inference_mod
            if inference_mod.canonical_runtime_name(target_subcmd) not in inference_mod.RUNTIME_API_MAP:
                sys.stderr.write(f"[Along Error] runtime '{target_subcmd}' has no custom endpoint support.\n")
                return 2
            try:
                ep = inference_mod.resolve(inference_name)
            except (hostconfig.HostConfigError, inference_mod.InferenceNotConfigured) as exc:
                sys.stderr.write(f"[Along Error] {exc}\n")
                return 2
            try:
                ep = inference_mod.ensure(ep)
            except inference_mod.InferenceUnavailable as exc:
                sys.stderr.write(f"[Along Error] {exc}\n")
                return 1
            try:
                launch = inference_mod.runtime_launch(target_subcmd, ep)
            except inference_mod.InferenceUnsupported as exc:
                sys.stderr.write(f"[Along Error] {exc}\n")
                return 2
            runner_kwargs["inference"] = launch

        if base_url:
            if not supports_base_url:
                sys.stderr.write(f"[Along Error] --base-url is not supported by runtime '{target_subcmd}'.\n")
                return 1
            runner_kwargs["base_url"] = base_url

        from alongkit import service_config
        if not dry_run:
            try:
                resolved = service_config.OperationalDefaults(
                    runtime=target_subcmd,
                    model=model,
                    effort=effort,
                    binary=service_config.resolve_runner_binary(target_subcmd, binary_override=binary),
                    role=role,
                )
                service_config.preflight_runtime(resolved, binary_override=binary)
            except service_config.RuntimeNotConfiguredError as exc:
                sys.stderr.write(f"[Along Runner Error] {exc}\n")
                return 1

        try:
            adapter = get_runner(target_subcmd, **runner_kwargs)
            record = adapter.execute_run(
                brief=brief,
                role=role,
                model=model,
                timeout=timeout,
                effort=effort,
            )
        except RuntimeError as exc:
            sys.stderr.write(f"[Along Runner Error] {exc}\n")
            return 1
        if isinstance(record, dict) and record.get("usage"):
            record["usage_summary"] = format_usage_summary(record["usage"])
        print(json.dumps(record, indent=2))
        ret = record.get("exit_code")
        return ret if ret is not None else 1

    from alongkit.hooks import HookEvent, HookEventType, evaluate_event, load_config
    config = load_config(repo_root)

    cmd_str = " ".join(args)
    effective_root = repo_root or os.getcwd()
    event = HookEvent(
        event_type=HookEventType.PRE_TOOL_USE,
        tool_name="run_command",
        tool_args={"CommandLine": cmd_str},
        workspace_root=effective_root,
        runtime="generic",
    )

    result = evaluate_event(event, repo_root=repo_root, config=config)
    if result.is_denied:
        sys.stderr.write(f"[Along Gate Error] {result.reason}\n")
        return 2

    exec_args = list(args)
    if len(exec_args) == 1 and not shutil.which(exec_args[0]):
        try:
            split_args = shlex.split(exec_args[0], posix=(os.name != "nt"))
            if split_args and shutil.which(split_args[0]):
                exec_args = split_args
        except ValueError:
            pass

    code = proc.run_passthrough(exec_args, cwd=repo_root)
    return code
