"""
graph.py — Supervisor + Workers Orchestration (Day 09 Sprint 1)
=====================================================================

Supervisor-Worker Pattern:
- AgentState: shared state across all nodes
- supervisor_node(): reads task, decides route
- route_decision(): keyword-based routing logic
- Graph structure: supervisor → [retrieval | policy_tool | synthesis] → END

Usage:
    python graph.py  # Run 2 test queries

Author: Trương Đức Thái (Supervisor Owner)
Date: 14/04/2026
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import json
import os
import time
from datetime import datetime
from typing import TypedDict, Literal, Optional

# Configuration
DEBUG = True

# ─────────────────────────────────────────────
# 1. Shared State — dữ liệu đi xuyên toàn graph
# ─────────────────────────────────────────────

class AgentState(TypedDict):
    """Shared state across all nodes in the graph."""
    
    # Input
    task: str                           # Câu hỏi đầu vào từ user

    # Supervisor decisions
    route_reason: str                   # Lý do route sang worker nào
    risk_high: bool                     # True → cần HITL hoặc human_review
    needs_tool: bool                    # True → cần gọi external tool qua MCP
    hitl_triggered: bool                # True → đã pause cho human review

    # Worker outputs
    retrieved_chunks: list              # Output từ retrieval_worker
    retrieved_sources: list             # Danh sách nguồn tài liệu
    policy_result: dict                 # Output từ policy_tool_worker
    mcp_tools_used: list                # Danh sách MCP tools đã gọi

    # Final output
    final_answer: str                   # Câu trả lời tổng hợp
    sources: list                       # Sources được cite
    confidence: float                   # Mức độ tin cậy (0.0 - 1.0)

    # Trace & history
    history: list                       # Lịch sử các bước đã qua
    workers_called: list                # Danh sách workers đã được gọi
    supervisor_route: str               # Worker được chọn bởi supervisor
    latency_ms: Optional[int]           # Thời gian xử lý (ms)
    run_id: str                         # ID của run này
    worker_io_log: list                 # Log chi tiết từng worker call




def make_initial_state(task: str) -> AgentState:
    """Khởi tạo state cho một run mới."""
    return {
        "task": task,
        "route_reason": "",
        "risk_high": False,
        "needs_tool": False,
        "hitl_triggered": False,
        "retrieved_chunks": [],
        "retrieved_sources": [],
        "policy_result": {},
        "mcp_tools_used": [],
        "final_answer": "",
        "sources": [],
        "confidence": 0.0,
        "history": [],
        "workers_called": [],
        "supervisor_route": "",
        "latency_ms": None,
        "run_id": f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "worker_io_log": [],
    }


# ─────────────────────────────────────────────
# 2. Routing Logic
# ─────────────────────────────────────────────

def route_decision_logic(task: str) -> tuple[str, str, bool]:
    """
    Keyword-based routing to decide which worker should handle this task.
    
    Returns: (worker_name, route_reason, risk_high)
    
    Routing rules:
    - Policy keywords (refund, policy, access, emergency) → policy_tool_worker
    - Retrieval keywords (P1, SLA, escalation, ticket, FAQ) → retrieval_worker
    - Default → retrieval_worker
    """
    
    task_lower = task.lower()
    
    # Keywords for policy_tool_worker
    policy_keywords = [
        "hoàn tiền", "refund", 
        "cấp quyền", "access", "permission",
        "chính sách", "policy",
        "khẩn cấp", "emergency",
        "admin", "contractor",
        "flash sale", "digital product",
        "license", "level 3", "5 lần"
    ]
    
    # Keywords for retrieval_worker
    retrieval_keywords = [
        "p1", "sla", 
        "escalation", "ticket",
        "helpdesk", "support",
        "ir", "faq",
        "leave", "lương", "salary"
    ]
    
    # Risk keywords (escalation needed)
    risk_keywords = [
        "2am", "khẩn cấp", "emergency", 
        "không rõ", "err-", "lỗi"
    ]
    
    has_policy_kw = any(kw in task_lower for kw in policy_keywords)
    has_retrieval_kw = any(kw in task_lower for kw in retrieval_keywords)
    has_risk = any(kw in task_lower for kw in risk_keywords)
    
    route = "retrieval_worker"
    route_reason = ""
    risk_high = has_risk
    
    # Decision logic: priority is policy > retrieval > default
    if has_policy_kw and has_retrieval_kw:
        # Ambiguous: both keywords present → prioritize policy (safer)
        route = "policy_tool_worker"
        matched_policy = [kw for kw in policy_keywords if kw in task_lower][:1]
        matched_retrieval = [kw for kw in retrieval_keywords if kw in task_lower][:1]
        route_reason = f"Both policy + retrieval keywords found. Policy priority: {matched_policy[0] if matched_policy else '?'}"
    elif has_policy_kw:
        route = "policy_tool_worker"
        matched = [kw for kw in policy_keywords if kw in task_lower][:1]
        route_reason = f"Policy keyword detected: '{matched[0] if matched else '?'}'"
    elif has_retrieval_kw:
        route = "retrieval_worker"
        matched = [kw for kw in retrieval_keywords if kw in task_lower][:1]
        route_reason = f"Retrieval keyword detected: '{matched[0] if matched else '?'}'"
    else:
        route = "retrieval_worker"
        route_reason = "Default routing — no specific keywords matched"
    
    if risk_high:
        matched_risk = [kw for kw in risk_keywords if kw in task_lower][:1]
        route_reason += f" | risk_high: '{matched_risk[0] if matched_risk else '?'}'"
    
    return route, route_reason, risk_high



# ─────────────────────────────────────────────
# 3. Supervisor Node — quyết định route
# ─────────────────────────────────────────────

def supervisor_node(state: AgentState) -> AgentState:
    """
    Supervisor phân tích task và quyết định:
    1. Route sang worker nào
    2. Có cần MCP tool không
    3. Có risk cao cần HITL không
    """
    task = state["task"]
    
    if DEBUG:
        print(f"\n{'='*70}")
        print(f"🔍 SUPERVISOR_NODE")
        print(f"{'='*70}")
        print(f"Task: {task}")
    
    # Route decision
    route, route_reason, risk_high = route_decision_logic(task)
    
    # Log decision
    supervisor_log = {
        "node": "supervisor_node",
        "timestamp": datetime.now().isoformat(),
        "task": task,
        "route": route,
        "route_reason": route_reason,
        "risk_high": risk_high,
    }
    
    state["supervisor_route"] = route
    state["route_reason"] = route_reason
    state["risk_high"] = risk_high
    state["worker_io_log"].append(supervisor_log)
    state["history"].append(f"[supervisor] route={route}, reason={route_reason}")
    
    if DEBUG:
        print(f"Route: {route}")
        print(f"Route reason: {route_reason}")
        print(f"Risk high: {risk_high}")
    
    return state


# ─────────────────────────────────────────────
# 4. Route Decision — conditional edge
# ─────────────────────────────────────────────

def route_decision(state: AgentState) -> Literal["retrieval_worker", "policy_tool_worker", "human_review"]:
    """
    Trả về tên worker tiếp theo dựa vào supervisor_route trong state.
    Đây là conditional edge của graph.
    """
    route = state.get("supervisor_route", "retrieval_worker")
    
    # Override to human_review nếu risk_high
    if state.get("risk_high") and "err-" in state["task"].lower():
        return "human_review"
    
    return route  # type: ignore



# ─────────────────────────────────────────────
# 5. Human Review Node — HITL placeholder
# ─────────────────────────────────────────────

def human_review_node(state: AgentState) -> AgentState:
    """
    HITL node: pause và chờ human approval.
    Trong lab này, implement dưới dạng placeholder (in ra warning).
    """
    if DEBUG:
        print(f"\n⚠️  HUMAN_REVIEW NODE")
    
    state["hitl_triggered"] = True
    state["workers_called"].append("human_review")
    
    log_entry = {
        "node": "human_review",
        "timestamp": datetime.now().isoformat(),
        "task": state["task"],
        "risk_reason": state.get("route_reason"),
        "status": "escalated - awaiting human input"
    }
    state["worker_io_log"].append(log_entry)
    state["history"].append("[human_review] HITL triggered")
    
    if DEBUG:
        print(f"   Task: {state['task']}")
        print(f"   Risk reason: {state.get('route_reason')}")
        print(f"   Action: Escalated to human (lab mode: auto-approved)\n")
    
    # Auto-approve để pipeline tiếp tục (lab mode)
    # Sau khi human approve, route về retrieval để lấy evidence
    state["supervisor_route"] = "retrieval_worker"
    
    return state


# ─────────────────────────────────────────────
# 6. Worker Stub Nodes (Will be replaced by actual workers in Sprint 2)
# ─────────────────────────────────────────────

def retrieval_worker_node(state: AgentState) -> AgentState:
    """Stub: Retrieval Worker — sẽ được implement trong Sprint 2."""
    
    if DEBUG:
        print(f"\n📚 RETRIEVAL_WORKER")
    
    state["workers_called"].append("retrieval_worker")
    
    log_entry = {
        "node": "retrieval_worker",
        "timestamp": datetime.now().isoformat(),
        "task": state["task"],
        "status": "stub - will be implemented in Sprint 2",
        "retrieved_count": 2,
    }
    state["worker_io_log"].append(log_entry)
    
    # Placeholder output để test graph chạy được
    state["retrieved_chunks"] = [
        {"text": "SLA P1: phản hồi 15 phút, xử lý 4 giờ.", "source": "sla_p1_2026.txt", "score": 0.92},
        {"text": "Escalation: nếu P1 quá SLA → escalate lên Manager.", "source": "sla_p1_2026.txt", "score": 0.85},
    ]
    state["retrieved_sources"] = ["sla_p1_2026.txt"]
    state["history"].append(f"[retrieval_worker] retrieved {len(state['retrieved_chunks'])} chunks (stub)")
    
    if DEBUG:
        print(f"   Retrieved: {len(state['retrieved_chunks'])} chunks from {len(state['retrieved_sources'])} sources")
    
    return state


def policy_tool_worker_node(state: AgentState) -> AgentState:
    """Stub: Policy Tool Worker — sẽ được implement trong Sprint 2."""
    
    if DEBUG:
        print(f"\n⚖️  POLICY_TOOL_WORKER")
    
    state["workers_called"].append("policy_tool_worker")
    
    log_entry = {
        "node": "policy_tool_worker",
        "timestamp": datetime.now().isoformat(),
        "task": state["task"],
        "status": "stub - will be implemented in Sprint 2",
        "policy_matched": "refund_policy_v4",
    }
    state["worker_io_log"].append(log_entry)
    
    # Placeholder output
    state["policy_result"] = {
        "policy_applies": True,
        "policy_name": "refund_policy_v4",
        "confidence": 0.85,
        "source": "policy_refund_v4.txt",
    }
    state["history"].append(f"[policy_tool_worker] policy '{state['policy_result'].get('policy_name')}' applied")
    
    if DEBUG:
        print(f"   Policy: {state['policy_result'].get('policy_name')}")
    
    return state


def synthesis_worker_node(state: AgentState) -> AgentState:
    """Stub: Synthesis Worker — sẽ được implement trong Sprint 2."""
    
    if DEBUG:
        print(f"\n🔗 SYNTHESIS_WORKER")
    
    state["workers_called"].append("synthesis_worker")
    
    log_entry = {
        "node": "synthesis_worker",
        "timestamp": datetime.now().isoformat(),
        "retrieved_chunks": len(state.get("retrieved_chunks", [])),
        "policy_result": bool(state.get("policy_result")),
        "status": "stub - will be implemented in Sprint 2"
    }
    state["worker_io_log"].append(log_entry)
    
    # Build stub answer
    answer = f"[STUB ANSWER] Câu trả lời cho: {state['task']}"
    if state.get("retrieved_chunks"):
        answer += f" (Retrieved {len(state['retrieved_chunks'])} chunks)"
    if state.get("policy_result"):
        answer += f" (Applied policy: {state['policy_result'].get('policy_name')})"
    
    state["final_answer"] = answer
    state["sources"] = state.get("retrieved_sources", [])
    state["confidence"] = 0.75
    state["history"].append(f"[synthesis_worker] answer synthesized, confidence={state['confidence']}")
    
    if DEBUG:
        print(f"   Answer: {answer[:100]}...")
        print(f"   Sources: {state['sources']}")
    
    return state



# ─────────────────────────────────────────────
# 7. Build Graph
# ─────────────────────────────────────────────

def build_graph():
    """
    Xây dựng orchestrator: supervisor → route → workers → synthesis
    
    Implementation: Simple Python orchestrator (không cần LangGraph cho lab này)
    """
    
    def run_orchestration(state: AgentState) -> AgentState:
        """Main orchestration loop."""
        start_time = time.time()
        
        # Step 1: Supervisor decides route
        state = supervisor_node(state)
        
        # Step 2: Route to appropriate worker
        route = route_decision(state)
        
        if DEBUG:
            print(f"\nRouting to: {route}")
        
        if route == "human_review":
            state = human_review_node(state)
            # After human approval, continue with retrieval
            state = retrieval_worker_node(state)
        elif route == "policy_tool_worker":
            state = policy_tool_worker_node(state)
            # Policy worker may need retrieval context first for grounding
            if not state["retrieved_chunks"]:
                state = retrieval_worker_node(state)
        else:
            # Default: retrieval_worker
            state = retrieval_worker_node(state)
        
        # Step 3: Always synthesize
        state = synthesis_worker_node(state)
        
        # Calculate latency
        state["latency_ms"] = int((time.time() - start_time) * 1000)
        state["history"].append(f"[graph] completed in {state['latency_ms']}ms")
        
        return state
    
    return run_orchestration


# ─────────────────────────────────────────────
# 8. Public API
# ─────────────────────────────────────────────

_graph = build_graph()


def run_graph(task: str) -> AgentState:
    """
    Entry point: nhận câu hỏi, trả về AgentState với full trace.

    Args:
        task: Câu hỏi từ user

    Returns:
        AgentState với final_answer, trace, routing info, v.v.
    """
    state = make_initial_state(task)
    result = _graph(state)
    return result


# ─────────────────────────────────────────────
# 9. Test & Main
# ─────────────────────────────────────────────

def test_query(query: str):
    """Run a single query through the graph."""
    
    print(f"\n{'='*70}")
    print(f"🚀 QUERY: {query}")
    print(f"{'='*70}")
    
    result = run_graph(query)
    
    # Print results
    print(f"\n{'='*70}")
    print(f"📊 RESULTS")
    print(f"{'='*70}")
    print(f"Route reason: {result.get('route_reason')}")
    print(f"Risk high: {result.get('risk_high')}")
    print(f"Workers called: {result.get('workers_called')}")
    print(f"Final answer: {result.get('final_answer')[:150]}...")
    print(f"Confidence: {result.get('confidence')}")
    print(f"Latency: {result.get('latency_ms')}ms")
    
    print(f"\n📝 Worker IO Log:")
    for i, log in enumerate(result.get('worker_io_log', [])):
        print(f"  {i+1}. {log.get('node', '?')} @ {log.get('timestamp', '?')}")
    
    return result


def main():
    """Main entry point."""
    
    print("\n" + "="*70)
    print("🤖 LAB DAY 09 — GRAPH ORCHESTRATION (SPRINT 1)")
    print("="*70)
    print("Author: Trương Đức Thái (Supervisor Owner)")
    print("Date: 14/04/2026")
    
    # Ensure output directory
    os.makedirs("artifacts/traces", exist_ok=True)
    
    # Test queries
    test_queries = [
        "SLA ticket P1 là bao lâu?",  # Should route to retrieval_worker
        "Chính sách hoàn tiền cho Flash Sale là gì?",  # Should route to policy_tool_worker
    ]
    
    all_results = []
    for query in test_queries:
        result = test_query(query)
        all_results.append(result)
    
    # Summary
    print(f"\n{'='*70}")
    print(f"📈 SUMMARY")
    print(f"{'='*70}")
    print(f"Total queries: {len(test_queries)}")
    print(f"Queries completed: {len(all_results)}")
    
    # Save traces
    trace_file = f"artifacts/traces/supervisor_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
    
    with open(trace_file, 'w', encoding='utf-8') as f:
        for i, result in enumerate(all_results):
            trace_entry = {
                "query_id": i + 1,
                "task": result.get("task"),
                "route_reason": result.get("route_reason"),
                "risk_high": result.get("risk_high"),
                "workers_called": result.get("workers_called"),
                "final_answer": result.get("final_answer")[:200],
                "confidence": result.get("confidence"),
                "latency_ms": result.get("latency_ms"),
                "hitl_triggered": result.get("hitl_triggered"),
                "timestamp": datetime.now().isoformat(),
            }
            f.write(json.dumps(trace_entry, ensure_ascii=False) + "\n")
    
    print(f"\n✅ Trace saved: {trace_file}")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()


def save_trace(state: AgentState, output_dir: str = "./artifacts/traces") -> str:
    """Lưu trace ra file JSON."""
    os.makedirs(output_dir, exist_ok=True)
    filename = f"{output_dir}/{state['run_id']}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return filename


# ─────────────────────────────────────────────
# 8. Manual Test
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("Day 09 Lab — Supervisor-Worker Graph")
    print("=" * 60)

    test_queries = [
        "SLA xử lý ticket P1 là bao lâu?",
        "Khách hàng Flash Sale yêu cầu hoàn tiền vì sản phẩm lỗi — được không?",
        "Cần cấp quyền Level 3 để khắc phục P1 khẩn cấp. Quy trình là gì?",
    ]

    for query in test_queries:
        print(f"\n▶ Query: {query}")
        result = run_graph(query)
        print(f"  Route   : {result['supervisor_route']}")
        print(f"  Reason  : {result['route_reason']}")
        print(f"  Workers : {result['workers_called']}")
        print(f"  Answer  : {result['final_answer'][:100]}...")
        print(f"  Confidence: {result['confidence']}")
        print(f"  Latency : {result['latency_ms']}ms")

        # Lưu trace
        trace_file = save_trace(result)
        print(f"  Trace saved → {trace_file}")

    print("\n✅ graph.py test complete. Implement TODO sections in Sprint 1 & 2.")