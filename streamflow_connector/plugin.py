from streamflow.ext.plugin import StreamFlowPlugin

from streamflow.plugins.unito.simplicitee.connector import SimpliciTEEConnector


class SimpliciTEEStreamFlowPlugin(StreamFlowPlugin):
    def register(self) -> None:
        self.register_connector("unito.simplicitee", SimpliciTEEConnector)
