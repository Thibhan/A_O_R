import logging
from langchain.agents import create_agent
from LLM.LLM_Pipeline.LLM import MODEL_NAME
from langchain_ollama import ChatOllama
from enum import Enum


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
#see the time agent  start and end ,

# enumeration for state offagent
class AgentState(Enum):
    IDLE = "idle"        # agent has not started yet
    RUNNING = "running"  # agent is working
    DONE = "done"        # agent finished successfully
    FAILED = "failed"    # agent stopped because of an error



class Agent:
    """
    Base class for all AOR agents.

    A child class only overrides what changes:
    name, system_prompt, tools, temperature, build_input, parse_output.
    """

    name = "agent"
    system_prompt = "You are a helpful assistant."
    tools = []          # list of functions the agent can call
    temperature = 0.1   # low value = stable answers

    def __init__(self, model_name: str = MODEL_NAME):
        self.logger = logging.getLogger(self.name)
        self.state = AgentState.IDLE
        self.last_error = None
        model = ChatOllama(model=model_name, temperature=self.temperature)
        self._agent = create_agent(
            model=model,
            tools=self.tools,
            system_prompt=self.system_prompt,
        )

    def build_input(self, source) -> str:
        """

        Turn the raw source (text, file path, ...) into the user message."""
        return str(source)

    def parse_output(self, text: str):
        """Turn the final text of the model into what the caller needs."""
        return text

    def run(self, source):
        """Run the agent on a source, track its state and return the parsed result."""
        self.state = AgentState.RUNNING
        self.last_error = None
        self.logger.info("started")
        try:
            result = self._agent.invoke(
                {"messages": [{"role": "user", "content": self.build_input(source)}]}
            )
            output = self.parse_output(result["messages"][-1].content)
            self.state = AgentState.DONE
            self.logger.info("finished")
            return output
        except Exception as error:
            self.state = AgentState.FAILED
            self.last_error = error
            self.logger.error("failed: %s", error)
            raise
"""Need to put in agent for extraction off  nlp  change heritage classe  of class of Agent 
agent extract the in formation ater transform in ontologie ,call llm to modify by nlp, help trip extract by video of tiktot"""