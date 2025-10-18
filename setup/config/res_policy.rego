package policy
import rego.v1

default allow = false
ear := input["submods"]["cpu0"]
snp := ear["ear.veraison.annotated-evidence"]["snp"]

allow if {
  endswith(data["resource-path"], "/test/keys/test2")
  ear["ear.status"] == "affirming"
  ear["ear.trustworthiness-vector"]["hardware"] == 2
  ear["ear.trustworthiness-vector"]["configuration"] == 2
  snp["measurement"] == "eTXndtxZVwSvLTxaxAhXJbevFPWkxjSOrXqSUjLCM5mxLPHd4yJ5GGp0CBBpeb1M"
}