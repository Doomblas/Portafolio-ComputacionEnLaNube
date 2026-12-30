package main

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type item struct {
	ID       string `json:"id"`
	Nombre   string `json:"nombre"`
	Cantidad int    `json:"cantidad"`
}

var validID = regexp.MustCompile(`^[A-Za-z0-9_-]{1,64}$`)

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

// Se utiliza RESP de Redis sin dependencias externas.
func redis(args ...string) (string, bool, error) {
	conn, err := net.DialTimeout("tcp", env("REDIS_ADDR", "db:6379"), 2*time.Second)
	if err != nil {
		return "", false, err
	}
	defer conn.Close()
	if err = conn.SetDeadline(time.Now().Add(3 * time.Second)); err != nil {
		return "", false, err
	}
	var req strings.Builder
	fmt.Fprintf(&req, "*%d\r\n", len(args))
	for _, a := range args {
		fmt.Fprintf(&req, "$%d\r\n%s\r\n", len(a), a)
	}
	if _, err = io.WriteString(conn, req.String()); err != nil {
		return "", false, err
	}
	reader := bufio.NewReader(conn)
	line, err := reader.ReadString('\n')
	if err != nil {
		return "", false, err
	}
	if len(line) < 3 || !strings.HasSuffix(line, "\r\n") {
		return "", false, errors.New("respuesta RESP inválida")
	}
	value := line[1 : len(line)-2]
	switch line[0] {
	case '+':
		return value, true, nil
	case '-':
		return "", false, errors.New(value)
	case '$':
		n, e := strconv.Atoi(value)
		if e != nil || n < -1 || n > 1<<20 {
			return "", false, errors.New("longitud RESP inválida")
		}
		if n == -1 {
			return "", false, nil
		}
		data := make([]byte, n+2)
		if _, e = io.ReadFull(reader, data); e != nil {
			return "", false, e
		}
		if string(data[n:]) != "\r\n" {
			return "", false, errors.New("respuesta RESP inválida")
		}
		return string(data[:n]), true, nil
	default:
		return "", false, errors.New("tipo RESP no admitido")
	}
}

func jsonResponse(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func problem(w http.ResponseWriter, code int, msg string) {
	jsonResponse(w, code, map[string]string{"error": msg})
}

func routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		jsonResponse(w, 200, map[string]any{"aplicacion": "Inventario APE09", "endpoints": []string{"GET /health", "POST /api/items", "GET /api/items/{id}"}})
	})
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		v, ok, e := redis("PING")
		if e != nil || !ok || v != "PONG" {
			problem(w, 503, "base de datos no disponible")
			return
		}
		jsonResponse(w, 200, map[string]string{"status": "ok", "db": "redis"})
	})
	mux.HandleFunc("POST /api/items", func(w http.ResponseWriter, r *http.Request) {
		var p item
		d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8192))
		d.DisallowUnknownFields()
		if e := d.Decode(&p); e != nil {
			problem(w, 400, "JSON inválido")
			return
		}
		if e := d.Decode(new(any)); e != io.EOF {
			problem(w, 400, "JSON inválido")
			return
		}
		p.Nombre = strings.TrimSpace(p.Nombre)
		if !validID.MatchString(p.ID) || p.Nombre == "" || len(p.Nombre) > 120 || p.Cantidad < 0 {
			problem(w, 400, "id, nombre o cantidad inválidos")
			return
		}
		data, e := json.Marshal(p)
		if e != nil {
			problem(w, 500, "error de serialización")
			return
		}
		_, ok, e := redis("SET", "ape09:item:"+p.ID, string(data), "NX")
		if e != nil {
			log.Printf("redis SET: %v", e)
			problem(w, 503, "base de datos no disponible")
			return
		}
		if !ok {
			problem(w, 409, "id existente")
			return
		}
		w.Header().Set("Location", "/api/items/"+p.ID)
		jsonResponse(w, 201, p)
	})
	mux.HandleFunc("GET /api/items/{id}", func(w http.ResponseWriter, r *http.Request) {
		id := r.PathValue("id")
		if !validID.MatchString(id) {
			problem(w, 400, "id inválido")
			return
		}
		v, ok, e := redis("GET", "ape09:item:"+id)
		if e != nil {
			log.Printf("redis GET: %v", e)
			problem(w, 503, "base de datos no disponible")
			return
		}
		if !ok {
			problem(w, 404, "producto no encontrado")
			return
		}
		var p item
		if e = json.Unmarshal([]byte(v), &p); e != nil {
			problem(w, 500, "dato inválido")
			return
		}
		jsonResponse(w, 200, p)
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		log.Printf("%s %s", r.Method, r.URL.Path)
		mux.ServeHTTP(w, r)
	})
}

func main() {
	cmd := "serve"
	if len(os.Args) > 1 {
		cmd = os.Args[1]
	}
	switch cmd {
	case "serve":
		addr := ":" + env("PORT", "8080")
		log.Printf("API de inventario en %s; Redis: %s", addr, env("REDIS_ADDR", "db:6379"))
		s := &http.Server{Addr: addr, Handler: routes(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 10 * time.Second, IdleTimeout: 30 * time.Second}
		log.Fatal(s.ListenAndServe())
	case "health":
		client := &http.Client{Timeout: 4 * time.Second}
		res, err := client.Get("http://127.0.0.1:" + env("PORT", "8080") + "/health")
		if err != nil {
			log.Fatal(err)
		}
		defer res.Body.Close()
		if res.StatusCode != http.StatusOK {
			log.Fatalf("health HTTP %d", res.StatusCode)
		}
		fmt.Println("HTTP 200: API y conexión Redis correctas")
	default:
		log.Fatalf("comando desconocido %q; use serve o health", cmd)
	}
}
