# Etapa de compilación; el target builder representa la imagen sin optimizar.
FROM golang:1.24.11-alpine@sha256:ef75fa8822a4c0fb53a390548b3dc1c39639339ec3373c58f5441117e1ff46ae AS builder
WORKDIR /src
COPY go.mod main.go ./
RUN CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o /app . && go clean -cache
EXPOSE 8080
ENV PORT=8080 REDIS_ADDR=db:6379
ENTRYPOINT ["/app"]
CMD ["serve"]

# Etapa final: no contiene compilador, shell, fuentes ni librerías de desarrollo.
FROM scratch AS runtime
COPY --from=builder /app /app
USER 65532:65532
EXPOSE 8080
ENV PORT=8080 REDIS_ADDR=db:6379
ENTRYPOINT ["/app"]
CMD ["serve"]
