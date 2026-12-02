"""One function per command. Each returns a process exit code."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

from wing_parser import WingScene
from wing_parser.advisory import feedback as feedback_log
from wing_parser.cli import render
from wing_parser.showcontext import load_show_context
from wing_parser.showcontext.rewrite import apply_repairs


def _load(path: str | None, show: str | None = None, live: str | None = None) -> WingScene | None:
    """`live` is an IP rather than None when `--live` was passed
    (argparse enforces `file`/`--live` as mutually exclusive, so exactly
    one of `path`/`live` is meaningful on any call). The live branch
    supplies a different `RawScene` -- via `net.snapshot.take_snapshot` --
    and nothing else about scene-building changes (design doc S4.1).

    Kept as its own branch rather than threaded through `WingScene.load`
    because a live read can fail over the network (`OSError`, or
    `TimeoutError`/`IdentityError` from `net/identity.py`, both `OSError`
    or `ValueError` subclasses) in ways a file read never does, and the
    two failure vocabularies should not blur together.
    """
    if live is not None:
        try:
            from wing_parser.net.snapshot import take_snapshot
            context = load_show_context(show) if show is not None else None
            snapshot = take_snapshot(live)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return None

        # OSC is UDP, so an unreachable host raises nothing at all --
        # every leaf just times out and lands in `unresolved`, and the
        # except above never fires. take_snapshot reports that faithfully
        # (its docstring: a caller "must be able to tell 'empty' apart
        # from 'incomplete'"); reading only `.raw` threw the report away,
        # and an empty scene reached the advisory engine, which then
        # truthfully found nothing wrong with nothing. `doctor --live`
        # printed "No findings." for a desk it never reached.
        if not snapshot.raw.ae and not snapshot.raw.ce:
            # The guard is leaf-driven, but a console can fail at either
            # stage independently: walk_schema runs first, and the leaf
            # reads run after it, so `unresolved_nodes` can be empty while
            # every leaf timed out. Reporting only nodes would print "read
            # 0 of the 0 top-level nodes" and discard the one count that
            # actually says what happened.
            print(
                f"error: no console answered at {live}: read nothing at all "
                f"({len(snapshot.unresolved_nodes)} top-level node(s) and "
                f"{len(snapshot.unresolved_leaves)} leaf/leaves did not "
                f"answer). Check the address and that the desk is on the "
                f"network.",
                file=sys.stderr,
            )
            return None

        if snapshot.unresolved_nodes or snapshot.unresolved_leaves:
            # Partial is usable but must never look complete. Silence on
            # a clean read is deliberate: a warning printed every time
            # teaches the reader to skip it.
            print(
                f"warning: incomplete read from {live}: "
                f"{len(snapshot.unresolved_nodes)} node(s) and "
                f"{len(snapshot.unresolved_leaves)} leaf/leaves did not answer or could not be read"
                + (
                    f"; nodes: {', '.join(snapshot.unresolved_nodes)}"
                    if snapshot.unresolved_nodes
                    else ""
                ),
                file=sys.stderr,
            )

        return WingScene(snapshot.raw, context)
    try:
        return WingScene.load(path, show=show)
    except OSError:
        print(f"error: cannot open {path}", file=sys.stderr)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
    return None


def _run_advisory(scene: WingScene, profile: str | None = None) -> list | None:
    """Run the advisory rules, turning a hand-edited rule file's error
    into the same `error: <message>` shape `_load` already gives a bad
    scene file, instead of a traceback. `scene.advisory.run()` reads and
    validates `principles.yaml` and every show file on every call, so a
    typo'd `supersedes` id, a rule missing `id:`, a bare-string list
    entry, an unknown predicate operator, an unknown `for_each`, an
    unknown profile name, or a YAML syntax error can all still surface
    here — this is the CLI's copy of the same guard the MCP `_guard`
    decorator already gives those tools.
    """
    try:
        return scene.advisory.run(profile)
    except (KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return None


def analyze(args) -> int:
    scene = _load(args.file, live=getattr(args, "live", None))
    if scene is None:
        return 1
    print(render.scene_overview(scene))
    scene.classifier.flush()
    return 0


def channel(args) -> int:
    scene = _load(args.file, live=getattr(args, "live", None))
    if scene is None:
        return 1
    try:
        view = scene.channel(args.number)
    except KeyError as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 1
    print(render.channel_detail(view))
    scene.classifier.flush()
    return 0


def doctor(args) -> int:
    scene = _load(args.file, getattr(args, "show", None), getattr(args, "live", None))
    if scene is None:
        return 1
    if scene.show is not None:
        text = render.show_anomalies(scene.show.anomalies)
        if text:
            print(text, file=sys.stderr)
    profile = getattr(args, "profile", None)
    found = _run_advisory(scene, profile)
    if found is None:
        return 1
    if getattr(args, "json", False):
        print(json.dumps([asdict(f) for f in found], indent=2, ensure_ascii=False))
    else:
        print(render.findings(
            found,
            scene.advisory.suppressed(profile),
            off_event=scene.advisory.off_event(profile),
            declared_event=scene.advisory.declared_event(profile),
        ))
    scene.classifier.flush()
    return 0


def routing(args) -> int:
    scene = _load(args.file, live=getattr(args, "live", None))
    if scene is None:
        return 1
    print(render.routing(scene.routing.summary(), scene.unclassified()))
    scene.classifier.flush()
    return 0


def _diff_sides(args) -> tuple[tuple[str | None, str | None], ...]:
    """Work out which side is a file and which is a console.

    Returns ((before_path, before_live), (after_path, after_live)).

    A lone file belongs to whichever side `--live-*` did not claim --
    that is what lets `diff --live-before IP saved.snap` mean what it
    reads like, given argparse cannot express it positionally.
    """
    files = list(args.files)
    live_before = args.live_before
    live_after = args.live_after
    wanted = (live_before is None) + (live_after is None)

    if len(files) != wanted:
        raise ValueError(
            f"diff needs two sides: {wanted} file(s) and got {len(files)}. "
            f"Supply one .snap per side not given by --live-before/--live-after."
        )

    before_path = None if live_before is not None else files.pop(0)
    after_path = None if live_after is not None else files.pop(0)
    return (before_path, live_before), (after_path, live_after)


def diff(args) -> int:
    try:
        (before_path, before_live), (after_path, after_live) = _diff_sides(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    before = _load(before_path, live=before_live)
    if before is None:
        return 1
    after = _load(after_path, live=after_live)
    if after is None:
        return 1
    print(render.changes(before.diff(after), limit=args.limit))
    before.classifier.flush()
    after.classifier.flush()
    return 0


def feedback(args) -> int:
    scene = _load(args.scene, getattr(args, "show", None))
    if scene is None:
        return 1

    findings = _run_advisory(scene, getattr(args, "profile", None))
    if findings is None:
        return 1

    match = next(
        (f for f in findings if feedback_log.finding_id(f) == args.finding_id),
        None,
    )
    if match is None:
        print(
            f"error: no finding {args.finding_id!r} in {Path(args.scene).name}; "
            "run `wing doctor` to list current findings",
            file=sys.stderr,
        )
        scene.classifier.flush()
        return 1

    entry = feedback_log.record(
        match, args.verdict, note=args.note, scene=Path(args.scene).name
    )
    print(f"recorded {entry.verdict} for {entry.finding_id}")
    scene.classifier.flush()
    return 0


def showcontext_lint(args) -> int:
    try:
        context = load_show_context(args.file)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not context.anomalies:
        print(render.lint_clean(args.file, len(context.segments)))
        return 0

    print(render.show_anomalies(context.anomalies))
    if args.fix:
        text = render.show_repairs(apply_repairs(args.file))
        if text:
            print(text)
    else:
        print(render.lint_hint())
    return 0


def showcontext_import(args) -> int:
    if getattr(args, "no_assist", False) and args.mapping is None:
        print("error: --no-assist requires --map.", file=sys.stderr)
        return 2
    if args.mapping is not None and getattr(args, "one_shot", False):
        print(
            "error: --one-shot belongs to the wizard; drop --map to use it.",
            file=sys.stderr,
        )
        return 2
    if args.mapping is None:
        from wing_parser import config
        from wing_parser.showcontext.ingest.wizard import run_wizard

        return run_wizard(
            args.sheet,
            output=args.output,
            force=args.force,
            scene=args.scene,
            one_shot=bool(getattr(args, "one_shot", False)),
            knowledge_dir=config.knowledge_dir(),
        )

    from wing_parser import config
    from wing_parser.classifier import vocabulary as vocab_module
    from wing_parser.showcontext.ingest import build, emit, mapping, propose, sheet

    destination = Path(args.output) if args.output else None
    if destination is not None and destination.exists() and not args.force:
        print(
            f"error: {destination} already exists. Pass --force to replace it.",
            file=sys.stderr,
        )
        return 1

    try:
        raw = mapping.load_mapping(args.mapping)
        read = sheet.read_sheet(args.sheet, raw.sheet, raw.header_row)
        resolved = mapping.resolve_columns(raw, read.headers, read.last_column)
        # One read of classifier.yaml, not one per performer fragment:
        # Vocabulary.load merges the shipped defaults with this
        # directory's own edits through a single cache.read_raw call, and
        # every per-fragment resolve_fragment call works off the
        # already-merged, in-memory term list. classifier/resolve.py:31-40
        # measured the per-call-reread hazard this avoids -- 3.4 s for 50
        # per-name lookups against 65 ms for one load -- and the cuesheet
        # domain is designed to grow one entry per term ever seen.
        vocabulary = vocab_module.Vocabulary.load(config.knowledge_dir())
        # A hand-edit mistake in classifier.yaml (an unknown kind, a
        # dangling set, a shape term_from_user cannot parse at all) is
        # skipped and reported through vocabulary.problems, never
        # raised -- surface it now, or it silently changes what
        # resolves without ToanAZ ever seeing why (fix round 1, R2).
        for problem in vocabulary.problems:
            print(f"warning: {problem}", file=sys.stderr)
        # build.build belongs inside this try: it is what reads
        # `vocabulary.effective()`, and the README tells ToanAZ to
        # hand-edit classifier.yaml, so a malformed one must be an error
        # line and not a traceback. Vocabulary.load already turned a
        # malformed ENTRY into a .problems warning above and skipped it;
        # only malformed YAML itself (a syntax error, or a domain that is
        # not a mapping) still reaches this except, raised by
        # cache.read_raw before Vocabulary ever gets to parse an entry.
        result = build.build(
            read.rows,
            resolved,
            vocabulary,
            blank_rows=read.blank_rows,
            # Same pipeline, same behavior: the wizard passes headers so
            # an unmapped technical column folds into a visible comment;
            # omitting it here would drop those cells silently.
            headers=read.headers,
        )
    except (OSError, ValueError, sheet.MissingExtra) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    proposals = None
    if args.scene is not None:
        scene = _load(args.scene)
        if scene is None:
            return 1
        proposals = propose.for_segments(result, scene)

    text = emit.render(Path(args.sheet).stem, result, proposals)

    if destination is None:
        print(text)
    else:
        destination.write_text(text, encoding="utf-8")
        print(render.import_summary(destination, result), file=sys.stderr)
    return 0
