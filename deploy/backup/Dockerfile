FROM alpine:3.20
RUN apk add --no-cache postgresql16-client age rclone tzdata ca-certificates curl
COPY backup.sh restore.sh run.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/*.sh
CMD ["run.sh"]
