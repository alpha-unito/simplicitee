#!/bin/bash
# ---- Defaults (override via env before sourcing) ----------------------------
: "${LOG_LEVEL:=DEBUG}"          # DEBUG, INFO, WARN, ERROR (or 10/20/30/40)
: "${LOG_TIME_FMT:=%Y-%m-%dT%H:%M:%S%z}"
: "${LOG_NAME:=${0##*/}}"       # name shown in logs; default is caller script
: "${LOG_USE_COLOR:=auto}"      # auto|always|never
: "${LOG_FILE:=}"               # optional path to also write plain logs

# ---- Level mapping ----------------------------------------------------------
_log_level_num() {
  local lvl="${1^^}"
  case "$lvl" in
    DEBUG|10) echo 10 ;;
    INFO|20)  echo 20 ;;
    WARN|WARNING|30) echo 30 ;;
    ERROR|ERR|40) echo 40 ;;
    *) echo 20 ;;  # default INFO
  esac
}

# Compute numeric level once
__LOG_LEVEL_N=$(_log_level_num "$LOG_LEVEL")

# ---- Color helpers ----------------------------------------------------------
__log_should_color() {
  case "$LOG_USE_COLOR" in
    always) return 0 ;;
    never)  return 1 ;;
    *)      [[ -t 2 ]] && [[ -z ${NO_COLOR-} ]] ;;  # color if stderr is a tty
  esac
}
__log_color() {
  __log_should_color || { printf '%s' "$2"; return; }
  printf '\033[%sm%s\033[0m' "$1" "$2"
}

# ---- Core logger ------------------------------------------------------------
_log() {
  local lvl="$1"; shift || true
  local lvl_n=$(_log_level_num "$lvl")
  (( lvl_n < __LOG_LEVEL_N )) && return 0

  local ts; ts="$(date +"$LOG_TIME_FMT")"
  local lvl_uc="${lvl^^}"

  # Color only the level token if enabled
  local lvl_disp="$lvl_uc"
  case "$lvl_uc" in
    DEBUG) lvl_disp=$(__log_color 36 "$lvl_uc") ;;
    INFO)  lvl_disp=$(__log_color 32 "$lvl_uc") ;;
    WARN)  lvl_disp=$(__log_color 33 "$lvl_uc") ;;
    ERROR) lvl_disp=$(__log_color 31 "$lvl_uc") ;;
  esac

  local text=""
  if (($#)); then
    # Support printf-style formatting: log_info "Hi %s:%d" "$h" "$p"
    printf -v text "$@"
  fi

  # To terminal (colorized level)
  if __log_should_color; then
    printf '[%s] [%s] %s: %s\n' "$ts" "$lvl_disp" "$LOG_NAME" "$text" >&2
  else
    printf '[%s] [%s] %s: %s\n' "$ts" "$lvl_uc" "$LOG_NAME" "$text" >&2
  fi

  # Optional file (always plain, no ANSI)
  if [[ -n $LOG_FILE ]]; then
    printf '[%s] [%s] %s: %s\n' "$ts" "$lvl_uc" "$LOG_NAME" "$text" >> "$LOG_FILE"
  fi
}

# ---- Public API -------------------------------------------------------------
log_debug() { _log DEBUG "$@"; }
log_info()  { _log INFO  "$@"; }
log_warn()  { _log WARN  "$@"; }
log_error() { _log ERROR "$@"; }

# Change level at runtime: log_set_level DEBUG
log_set_level() { __LOG_LEVEL_N=$(_log_level_num "$1"); }

# Scalar-only variable logger: prints NAME=value (shell-escaped)
log_var() {
  local name=$1
  if [[ -z ${name-} ]]; then
    printf 'usage: log_var VAR_NAME\n' >&2
    return 2
  fi
  if [[ ! ${!name+x} ]]; then
    # Also hint in debug logs
    _log DEBUG '%s: (unset)' "$name"
    printf '%s: (unset)\n' "$name"
    return 1
  fi
  printf '%s=%q\n' "$name" "${!name}"
}

