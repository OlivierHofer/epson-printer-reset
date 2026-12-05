#!/bin/bash
cd "$(dirname "$0")"
xattr -cr "L3250 Reset.app" 2>/dev/null || true
open "L3250 Reset.app"
