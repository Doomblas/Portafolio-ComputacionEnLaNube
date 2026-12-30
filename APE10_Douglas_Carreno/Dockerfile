FROM golang:1.24.11-alpine@sha256:ef75fa8822a4c0fb53a390548b3dc1c39639339ec3373c58f5441117e1ff46ae AS builder
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download && go mod verify
COPY main.go ./
COPY certs/global-bundle.pem certs/global-bundle.pem
RUN CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o /app .
FROM scratch AS runtime
COPY --from=builder /app /app
USER 65532:65532
ENV PORT=8080 DB_NAME=inventario DB_TLS=verify
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --retries=3 CMD ["/app","health"]
ENTRYPOINT ["/app"]
CMD ["serve"]
