FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

# Die Yarn-Paketquelle im Basis-Image hat einen abgelaufenen GPG-Schlüssel – dann scheitert
# apt-get update im Docker-in-Docker-Feature. Yarn wird nicht gebraucht (alles läuft über npm).
RUN rm -f /etc/apt/sources.list.d/yarn*.list
