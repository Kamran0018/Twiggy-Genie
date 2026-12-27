"""Real LangGraph StateGraph orchestrating the Twiggy Genie agent."""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from .nodes import make_nodes
from .state import AgentState

# Process-local checkpointer keyed by "<user_id>:<conversation_id>".
# Durable cross-restart state is persisted in AgentConversation.last_context (no JWTs stored).
DEFAULT_CHECKPOINTER = InMemorySaver()


def build_agent_graph(tool_caller, intent_planner, checkpointer=None):
    """Compile and return the LangGraph StateGraph with conditional routing and checkpointing."""
    nodes = make_nodes(tool_caller, intent_planner)

    graph = StateGraph(AgentState)
    graph.add_node('receive_message', nodes['receive_message'])
    graph.add_node('understand_intent', nodes['understand_intent'])
    graph.add_node('decide_action', nodes['decide_action'])
    graph.add_node('call_mcp_tool', nodes['call_mcp_tool'])
    graph.add_node('validate_tool_result', nodes['validate_tool_result'])
    graph.add_node('check_pending_approval', nodes['check_pending_approval'])
    graph.add_node('generate_response', nodes['generate_response'])
    graph.add_node('handle_error', nodes['handle_error'])

    graph.add_edge(START, 'receive_message')

    def after_receive(state: AgentState) -> str:
        return 'handle_error' if state.get('status') == 'error' else 'understand_intent'

    def after_understand(state: AgentState) -> str:
        return 'handle_error' if state.get('status') == 'error' else 'decide_action'

    def after_decide(state: AgentState) -> str:
        status = state.get('status')
        if status == 'error':
            return 'handle_error'
        if status == 'awaiting_approval':
            return 'check_pending_approval'
        if status in ('clarification_needed', 'completed'):
            return 'generate_response'
        return 'call_mcp_tool'

    def after_call(state: AgentState) -> str:
        return 'handle_error' if state.get('status') == 'error' else 'validate_tool_result'

    def after_validate(state: AgentState) -> str:
        return 'handle_error' if state.get('status') == 'error' else 'generate_response'

    graph.add_conditional_edges('receive_message', after_receive)
    graph.add_conditional_edges('understand_intent', after_understand)
    graph.add_conditional_edges('decide_action', after_decide)
    graph.add_conditional_edges('call_mcp_tool', after_call)
    graph.add_conditional_edges('validate_tool_result', after_validate)
    graph.add_edge('check_pending_approval', END)
    graph.add_edge('generate_response', END)
    graph.add_edge('handle_error', END)

    return graph.compile(checkpointer=checkpointer if checkpointer is not None else DEFAULT_CHECKPOINTER)
