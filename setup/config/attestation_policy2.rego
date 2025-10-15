package policy
import rego.v1

# ---- Defaults (AR4SI vector meanings kept from the template) ----
default executables := 23    # unknown/unapproved executables
default hardware    := 2    # hardware not recognized (we won't use this)
default configuration := 2  # config info unavailable