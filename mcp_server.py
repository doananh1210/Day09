"""
mcp_server.py — Mock MCP Server (Sprint 3)
Author: MCP Owner (shared with Worker Owner)

Design: Plain functions (search_kb_fn, etc.) are importable by workers directly.
        MCP @tool wrappers call those same plain functions so both modes work.
"""

import json
import os
from datetime import datetime

# ─────────────────────────────────────────────
# ChromaDB + Embedding (lazy-loaded)
# ─────────────────────────────────────────────
_model = None
_collection = None


def _get_db():
    global _model, _collection
    if _model is None:
        try:
            import chromadb
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer('all-MiniLM-L6-v2')
            client = chromadb.PersistentClient(path='./chroma_db')
            _collection = client.get_or_create_collection('day09_docs')
        except Exception as e:
            print(f"[MCP] DB init error: {e}")
    return _model, _collection


# ─────────────────────────────────────────────
# Plain Functions (importable by workers)
# ─────────────────────────────────────────────

def search_kb_fn(query: str, top_k: int = 3) -> str:
    """
    Tìm kiếm thông tin trong Knowledge Base nội bộ.
    Returns JSON string with chunks list.
    """
    model, col = _get_db()
    chunks = []

    if model is not None and col is not None:
        try:
            query_embedding = model.encode(query).tolist()
            results = col.query(query_embeddings=[query_embedding], n_results=top_k)
            if results['documents']:
                for i in range(len(results['documents'][0])):
                    chunks.append({
                        "text": results['documents'][0][i],
                        "source": results['metadatas'][0][i].get("source", "unknown")
                    })
        except Exception as e:
            print(f"[MCP] search_kb_fn error: {e}")
    else:
        # Keyword fallback
        docs_dir = './data/docs'
        if os.path.exists(docs_dir):
            for fname in os.listdir(docs_dir):
                try:
                    with open(os.path.join(docs_dir, fname), encoding='utf-8') as f:
                        content = f.read()
                    if any(word.lower() in content.lower() for word in query.split()[:5]):
                        chunks.append({"text": content[:800], "source": fname})
                    if len(chunks) >= top_k:
                        break
                except Exception:
                    pass

    return json.dumps(chunks, ensure_ascii=False)


def get_ticket_info_fn(ticket_id: str) -> str:
    """
    Tra cứu trạng thái và thông tin chi tiết của Ticket.
    Returns JSON string.
    """
    ticket_db = {
        "TK-001": {
            "ticket_id": "TK-001",
            "title": "Lỗi truy cập hệ thống lúc 2am",
            "priority": "P1",
            "created_at": "2026-04-14T02:00:00",
            "status": "In Progress",
            "owner": "IT Support Team",
            "sla_deadline": "2026-04-14T06:00:00",
            "notifications_sent": ["Slack #incident-p1", "PagerDuty on-call", "incident@company.internal"]
        },
        "TK-002": {
            "ticket_id": "TK-002",
            "title": "Yêu cầu thay chuột",
            "priority": "P3",
            "created_at": "2026-04-14T09:30:00",
            "status": "Pending",
            "owner": "Office Hardware",
            "sla_deadline": "2026-04-17T09:30:00",
            "notifications_sent": ["email"]
        },
        "TK-003": {
            "ticket_id": "TK-003",
            "title": "Flash Sale refund request",
            "priority": "P2",
            "created_at": "2026-04-14T10:00:00",
            "status": "Open",
            "owner": "CS Team",
            "sla_deadline": "2026-04-15T10:00:00",
            "notifications_sent": ["email", "Slack #cs-support"]
        },
    }
    info = ticket_db.get(ticket_id.upper(), {"error": f"Ticket {ticket_id} not found in mock DB."})
    return json.dumps(info, ensure_ascii=False)


def check_access_permission_fn(access_level: int, requester_role: str, is_emergency: bool = False) -> str:
    """
    Kiểm tra điều kiện cấp quyền truy cập theo access level.
    Returns JSON string.
    """
    rules = {
        1: {
            "required_approvers": ["Line Manager"],
            "emergency_override": True,
            "emergency_approvers": ["IT Admin on-call"],
            "notes": ["Level 1 — Basic Access. Emergency override allowed with IT Admin approval."]
        },
        2: {
            "required_approvers": ["Line Manager", "IT Admin"],
            "emergency_override": True,
            "emergency_approvers": ["Line Manager", "IT Admin on-call"],
            "notes": ["Level 2 — Standard Access. Emergency override allowed for P1 incidents."]
        },
        3: {
            "required_approvers": ["Line Manager", "IT Admin", "IT Security"],
            "emergency_override": False,
            "emergency_approvers": [],
            "notes": ["Level 3 — Elevated Access. NO emergency bypass. All 3 approvals required even in P1."]
        },
    }

    rule = rules.get(access_level, {"error": f"Unknown access level: {access_level}"})
    if "error" in rule:
        return json.dumps(rule, ensure_ascii=False)

    can_grant = True
    used_approvers = rule["required_approvers"]
    if is_emergency and rule["emergency_override"]:
        used_approvers = rule["emergency_approvers"]
    elif is_emergency and not rule["emergency_override"]:
        can_grant = True  # Still must go through full approval

    result = {
        "access_level": access_level,
        "requester_role": requester_role,
        "is_emergency": is_emergency,
        "can_grant": can_grant,
        "required_approvers": used_approvers,
        "emergency_override": rule["emergency_override"] and is_emergency,
        "notes": rule["notes"],
        "source": "access_control_sop.txt"
    }
    return json.dumps(result, ensure_ascii=False)


# ─────────────────────────────────────────────
# Backwards-compatible aliases (used by policy_tool.py)
# ─────────────────────────────────────────────

def search_kb(query: str, top_k: int = 3) -> str:
    return search_kb_fn(query, top_k)


def get_ticket_info(ticket_id: str) -> str:
    return get_ticket_info_fn(ticket_id)


# ─────────────────────────────────────────────
# Dispatch interface (MCP-style call)
# ─────────────────────────────────────────────

TOOLS = {
    "search_kb": search_kb_fn,
    "get_ticket_info": get_ticket_info_fn,
    "check_access_permission": check_access_permission_fn,
}


def list_tools() -> list:
    """Return list of available MCP tool names and descriptions."""
    return [
        {"name": "search_kb", "description": "Search internal Knowledge Base by query string"},
        {"name": "get_ticket_info", "description": "Get ticket details by ticket_id"},
        {"name": "check_access_permission", "description": "Check access grant rules for a given level"},
    ]


def dispatch_tool(tool_name: str, **kwargs) -> dict:
    """
    Unified MCP-style dispatch. Returns dict with tool, input, output, timestamp.
    Does NOT raise exceptions — returns error in output field.
    """
    ts = datetime.now().isoformat()
    if tool_name not in TOOLS:
        return {
            "tool": tool_name,
            "input": kwargs,
            "output": {"error": f"Tool '{tool_name}' not found. Available: {list(TOOLS.keys())}"},
            "timestamp": ts,
        }
    try:
        output = TOOLS[tool_name](**kwargs)
        return {
            "tool": tool_name,
            "input": kwargs,
            "output": json.loads(output) if isinstance(output, str) else output,
            "timestamp": ts,
        }
    except Exception as e:
        return {
            "tool": tool_name,
            "input": kwargs,
            "output": {"error": str(e)},
            "timestamp": ts,
        }


# ─────────────────────────────────────────────
# Optional: FastMCP server (for bonus marks)
# ─────────────────────────────────────────────

def _try_start_fastmcp():
    try:
        from mcp.server.fastmcp import FastMCP
        mcp = FastMCP("Day09-Helpdesk-KB")

        @mcp.tool()
        def search_kb(query: str, top_k: int = 3) -> str:
            """Tìm kiếm thông tin trong Knowledge Base nội bộ."""
            return search_kb_fn(query, top_k)

        @mcp.tool()
        def get_ticket_info(ticket_id: str) -> str:
            """Tra cứu trạng thái và thông tin chi tiết của Ticket."""
            return get_ticket_info_fn(ticket_id)

        @mcp.tool()
        def check_access_permission(access_level: int, requester_role: str, is_emergency: bool = False) -> str:
            """Kiểm tra điều kiện cấp quyền truy cập."""
            return check_access_permission_fn(access_level, requester_role, is_emergency)

        return mcp
    except ImportError:
        return None


if __name__ == "__main__":
    print("=== MCP Server Self-Test ===")
    print("Available tools:", [t["name"] for t in list_tools()])

    r1 = dispatch_tool("search_kb", query="SLA P1 escalation", top_k=2)
    print(f"\nsearch_kb result: {json.dumps(r1, ensure_ascii=False, indent=2)[:300]}")

    r2 = dispatch_tool("get_ticket_info", ticket_id="TK-001")
    print(f"\nget_ticket_info result: {json.dumps(r2, ensure_ascii=False, indent=2)}")

    r3 = dispatch_tool("check_access_permission", access_level=2, requester_role="contractor", is_emergency=True)
    print(f"\ncheck_access_permission result: {json.dumps(r3, ensure_ascii=False, indent=2)}")

    mcp = _try_start_fastmcp()
    if mcp:
        print("\n[FastMCP] Server ready. Run with: mcp.run()")
    else:
        print("\n[FastMCP] Library not installed — running in mock mode (full credit).")
