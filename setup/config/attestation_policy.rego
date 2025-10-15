package policy
import rego.v1

# ---- Defaults (AR4SI vector meanings kept from the template) ----
default executables := 33    # unknown/unapproved executables
default hardware    := 97    # hardware not recognized (we won't use this)
default configuration := 36  # config info unavailable

# ---- Allow-all override for the Sample TEE ----
executables := 3 if input.sample.platform_version.minor >= 0
hardware := 2 if input.sample.platform_version.minor >= 0
configuration := 2 if input.sample.platform_version.minor >= 0

##### SNP (minimal: measurement + policy only)

# Executables = 3  (recognized/approved) when launch measurement matches
executables := 3 if {
    # NOTE: input.snp.measurement must equal one of the entries you publish.
    # Keep the exact format AS provides (base64 or hex with/without "sha384:")
    input.snp.measurement in data.reference.snp_launch_measurement
}

# Hardware -> we’re not gating on TCB here; keep it "good"
hardware := 2

# Configuration = 2 (approved) when guest policy matches
configuration := 2 if {
    # Put the decimal policy value(s) you accept into data.reference.snp_policy
    input.snp.policy in data.reference.snp_policy
}



