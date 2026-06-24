"""
API routes: graph info and run-the-binary endpoints.
"""

import logging
import subprocess

from flask import Blueprint, jsonify, request

from .. import config
from ..builder import build_status
from ..graph_db import read_graph_info
from ..output_parser import parse_output

logger = logging.getLogger(__name__)

bp = Blueprint("api", __name__, url_prefix="/api")


def _parse_run_params(body: dict) -> tuple[int, int, int] | None:
    """Extract & validate source/destination/threads. None on bad input."""
    try:
        source = int(body.get("source", config.DEFAULT_SOURCE))
        destination = int(body.get("destination", config.DEFAULT_DESTINATION))
        threads = int(body.get("threads", 0))
    except (TypeError, ValueError):
        return None

    threads = max(threads, 0)
    return source, destination, threads


@bp.route("/info")
def info():
    try:
        nodes, edges = read_graph_info()
        return jsonify({
            "ok": True,
            "nodes": nodes,
            "edges": edges,
            "build_error": build_status.error,
        })
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to read graph info")
        return jsonify({"ok": False, "error": str(exc)}), 500


@bp.route("/run", methods=["POST"])
def run():
    if build_status.error:
        return jsonify({"ok": False, "error": build_status.error}), 500
    if not config.BINARY_PATH.exists():
        return jsonify({"ok": False, "error": "Binary not built yet."}), 500

    body = request.get_json(force=True, silent=True) or {}
    params = _parse_run_params(body)
    if params is None:
        return jsonify({"ok": False, "error": "Invalid parameters"}), 400

    source, destination, threads = params
    cmd = [str(config.BINARY_PATH), str(destination), str(source), str(threads)]

    try:
        result = subprocess.run(
            cmd,
            cwd=str(config.BASE_DIR),
            capture_output=True,
            text=True,
            timeout=config.RUN_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "The program timed out. Graph is very large."}), 504
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to run binary")
        return jsonify({"ok": False, "error": str(exc)}), 500

    if result.returncode != 0:
        return jsonify({"ok": False, "error": result.stderr or result.stdout}), 400

    parsed = parse_output(result.stdout)
    parsed["ok"] = True
    return jsonify(parsed)