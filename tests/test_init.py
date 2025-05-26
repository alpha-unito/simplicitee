# import os
# import pytest
# from stee.commands.init import init
# from stee import CONF_FOLDER
# from stee.utils.configuration_file import ConfigurationFile

# @pytest.fixture
# def setup_conf_folder(tmp_path):
#     # Use a temporary directory for testing
#     test_conf_folder = tmp_path / ".stee"
#     os.environ["CONF_FOLDER"] = str(test_conf_folder)
#     return test_conf_folder

# def test_init_creates_config_file(setup_conf_folder):
#     ssh_config_path = "/path/to/mock/ssh_config"
#     host_name = "test_host"
#     step_name = "test_step"

#     # Call the init function
#     init(ssh_config_path, host_name, step_name)

#     # Check if the configuration file was created
#     config_files = list(setup_conf_folder.iterdir())
#     assert len(config_files) == 1
#     assert config_files[0].suffix == ".toml"

#     # Verify the contents of the configuration file
#     config = ConfigurationFile(config_files[0].name)
#     ssh_config = config.get_ssh_config()
#     assert ssh_config["path"] == ssh_config_path
#     assert ssh_config["host"] == host_name