# Part 2, Phase 1: sample application image.
# The base image is pinned by digest.
FROM python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# A fixed, numeric, non-root user. Kubernetes can only verify "runAsNonRoot" for a numeric ID.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

WORKDIR /srv
COPY requirements.txt .
# pip carries its own copies of msgpack, urllib3 and setuptools (pip/_vendor) at whatever versions that pip release
# was built with, and image scanners report them. The running application never calls pip, so it is removed
# once the requirements are installed: that closes those findings and leaves no installer in the image.
RUN pip install -r requirements.txt \
 && python -m pip uninstall -y pip
COPY app.py .

USER 10001:10001
EXPOSE 5050

# One worker, four threads. Login sessions live in this process's memory, so two worker
# processes would each hold different sessions and randomly sign people out.
#   --worker-tmp-dir /dev/shm : worker heartbeat files go to memory, so the container's
#                               filesystem can later be made read-only
#   --no-control-socket       : no admin socket (it would try to write under a home directory)
#   --access-logfile -        : request log to stdout, where "docker logs" and kubectl read it
#   --access-logformat        : the default format logs the whole request line, query string
#                               included, and the sign-in callback's query string carries the
#                               one-time authorization code. This format logs the path only (%(U)s),
#                               and the request id nginx assigned (X-Request-Id) so that a request
#                               can be followed from the proxy to the application.
CMD ["gunicorn", "--bind", "0.0.0.0:5050", "--workers", "1", "--threads", "4", \
     "--worker-tmp-dir", "/dev/shm", "--no-control-socket", "--access-logfile", "-", \
     "--access-logformat", "%(h)s %(t)s \"%(m)s %(U)s\" %(s)s %(b)s %(L)s \"%(a)s\" rid=%({x-request-id}i)s", \
     "app:app"]
