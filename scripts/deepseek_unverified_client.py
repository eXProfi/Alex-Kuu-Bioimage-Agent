"""Explicit compatibility stdio MCP client for packets requiring lead verification.

Installed SDK0.8 ``deepseek_mcp.task_client`` rejects packets whose
``verification`` is null before it reaches MCP. This adjacent helper uses the
same installed ``mcp``/``deepseek_mcp`` contracts to submit those packets and
to retain proof, without ever reporting PASS or applying a patch. A proposal
requires independent lead review (exit 3).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

LEAD_PREFIX = 'LEAD_VERIFICATION_REQUIRED:'


def ensure_unverified(task):
    """Admit only explicitly unverified packets requiring independent review."""
    if task.verification is not None:
        raise ValueError('This client only admits verification=null packets')
    if list(task.test_commands) != []:
        raise ValueError('Unverified packets must not carry test commands')
    reasons = [c[len(LEAD_PREFIX):].strip() for c in task.constraints
               if isinstance(c, str) and c.startswith(LEAD_PREFIX)]
    if not reasons or not any(reasons):
        raise ValueError('LEAD_VERIFICATION_REQUIRED reason constraint is required')


def proposal_exit_code(is_error, result):
    """3 for an explicit unverified proposal; 1 for anything unexpected."""
    if is_error or not isinstance(result, dict):
        return 1
    if result.get('status') != 'proposed':
        return 1
    if result.get('verification') is not None:
        return 1
    return 3


async def submit(request: Path, output: Path, project: Path) -> int:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from deepseek_mcp.contracts import TaskRequest

    task = TaskRequest.model_validate_json(request.read_bytes())
    ensure_unverified(task)
    output.mkdir(parents=True, exist_ok=False)
    environment = os.environ.copy()
    environment.setdefault('DEEPSEEK_DATA_DIR', str(project.resolve() / '.agent/deepseek/data'))
    identity = os.path.normcase(str(project.resolve())).encode('utf-8')
    environment.setdefault('DEEPSEEK_SESSION_NAMESPACE',
                            'project-' + hashlib.sha256(identity).hexdigest()[:20])
    params = StdioServerParameters(command=sys.executable, args=['-m', 'deepseek_mcp.server'],
                                  env=environment, cwd=str(project))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        initialized = await session.initialize()
        listed = await session.list_tools()
        next(tool for tool in listed.tools if tool.name == 'deepseek_implement')
        plan = await session.call_tool('deepseek_workflow_plan', {
            'parallel_authorization': 'granted', 'tasks': [{'task_id': task.task_id,
                'allowed_files': task.allowed_files, 'depends_on': [], 'independence': 'confirmed'}]})
        if plan.isError or task.task_id not in plan.structuredContent.get('launch_now', []):
            raise ValueError('Live planner did not admit this packet')
        reply = await session.call_tool('deepseek_implement', task.model_dump(mode='json'))
        result = reply.structuredContent
        if not isinstance(result, dict):
            raise TypeError('Worker returned no structured result')
        (output / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        (output / 'proposal.diff').write_bytes(result.get('patch', '').encode('utf-8'))
        summary = {key: result.get(key) for key in
                   ('task_id', 'session_id', 'revision', 'attempt', 'status', 'model', 'usage', 'unresolved')}
        summary['server_version'] = initialized.serverInfo.version
        summary['review_required'] = True
        summary['verification'] = result.get('verification')
        summary['artifacts'] = str(output)
        (output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(summary))
        return proposal_exit_code(reply.isError, result)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--project', type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    return asyncio.run(submit(args.request.resolve(), args.output.resolve(), args.project.resolve()))


if __name__ == '__main__':
    raise SystemExit(main())
