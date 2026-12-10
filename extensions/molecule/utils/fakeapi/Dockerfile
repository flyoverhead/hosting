FROM python:3.13-alpine
COPY fakeapi.py /usr/local/lib/fakeapi.py
USER nobody
EXPOSE 8080
CMD ["python3", "-u", "/usr/local/lib/fakeapi.py"]
