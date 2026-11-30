FROM nginx:1.27-alpine
RUN apk add --no-cache gettext
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY index.html /usr/share/nginx/html/index.html
COPY entrypoint.sh /usr/local/bin/mailsender-entrypoint.sh
RUN chmod +x /usr/local/bin/mailsender-entrypoint.sh
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1/health || exit 1
ENTRYPOINT ["/usr/local/bin/mailsender-entrypoint.sh"]
