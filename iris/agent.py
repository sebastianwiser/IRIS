"""Run an application's agent the IRIS way: its own tools, observed activity, a turn limit and no provider tracing."""
from agents import Runner, RunConfig


async def run_agent(agent, message, *, activity, max_turns):
    """The application chooses the agent, prompt and approved tools. Tracing stays off
    so conversations and inventory are not sent to the SDK tracing service."""
    return await Runner.run(agent, message, hooks=activity, max_turns=max_turns,
                            run_config=RunConfig(tracing_disabled=True))
