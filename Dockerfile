# Start from an official image that already has Python installed.
FROM python:3.14-slim

# Links the published image back to this repo on GitHub.
LABEL org.opencontainers.image.source=https://github.com/ikea48/EasyCTF

# Show print() output in `docker logs` straight away.
ENV PYTHONUNBUFFERED=1

# Copy the game in, make `play` and `scoreboard` commands that point at it,
# and run its self-check so a broken game never becomes an image.
COPY easyctf.py /usr/local/bin/easyctf
RUN chmod +x /usr/local/bin/easyctf \
 && ln -s easyctf /usr/local/bin/play \
 && ln -s easyctf /usr/local/bin/scoreboard \
 && easyctf selftest

# 9000 = your flag, 9100 = the scoreboard, 8080 = its web page. Publish them with -p when you run.
EXPOSE 9000 9100 8080

# `docker stop` sends Ctrl-C, which the game exits on cleanly.
STOPSIGNAL SIGINT

# With no command given, the container runs your flag server.
CMD ["easyctf"]
