# Production entry points for hefboom.ai's fleet: launchd runs `just <recipe>` here with PORT set.
# .env holds GREENPT_API_KEY, BODE_PASSWORD, BODE_PUBLIC_HOST and BODE_LETTER_BASE_URL.
set shell := ["bash", "-cu"]
set dotenv-load := true

# List recipes
default:
    @just --list

# The workbench on 127.0.0.1:$PORT, behind BODE_PASSWORD
prod-bode:
    cd submissions/hefboom-ai/harness && HARNESS_PORT="$PORT" exec node --experimental-strip-types --disable-warning=ExperimentalWarning server.ts

# The letter server on 127.0.0.1:$PORT; its links and QR codes carry BODE_LETTER_BASE_URL
prod-brief:
    cd submissions/hefboom-ai && exec python3 -B -m product.server --public-url "$BODE_LETTER_BASE_URL" --bind-port "$PORT" --workbench-url "${BODE_WORKBENCH_URL:-http://127.0.0.1:4010}"
