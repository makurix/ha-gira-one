FROM ghcr.io/home-assistant/home-assistant:2026.12.4@sha256:c3df3045f5b54ba0d889fe0f584284fb0c0feb249e2cfd93c1908e831d6cbfea AS hardware
USER 1000:1000
WORKDIR /workspace
ENTRYPOINT []

FROM python:3.14-slim@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f AS development
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir homeassistant==2026.12.4 home-assistant-frontend==20261125.7 \
    pillow==13.0.0 mutagen==1.48.1 ifaddr==0.2.0 securetar==2026.10.0 cronsim==2.8 -r /tmp/requirements.txt
RUN pip install --no-cache-dir pyotp==2.10.0 PyQRCode==1.2.1
ENV HOME=/tmp
USER 1000:1000
WORKDIR /workspace
CMD ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]
