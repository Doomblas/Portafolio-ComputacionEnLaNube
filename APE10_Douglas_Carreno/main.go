package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"database/sql"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"github.com/go-sql-driver/mysql"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"regexp"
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

//go:embed certs/global-bundle.pem
var rdsCA []byte

func openDB() (*sql.DB, error) {
	addr := env("DB_ADDR", "db:3306")
	user, password := os.Getenv("DB_USER"), os.Getenv("DB_PASSWORD")
	if user == "" || password == "" {
		return nil, errors.New("DB_USER y DB_PASSWORD son obligatorios")
	}
	tlsMode := env("DB_TLS", "verify")
	cfg := mysql.NewConfig()
	cfg.User, cfg.Passwd, cfg.Net, cfg.Addr, cfg.DBName = user, password, "tcp", addr, env("DB_NAME", "inventario")
	cfg.Timeout = 5 * time.Second
	cfg.ReadTimeout = 5 * time.Second
	cfg.WriteTimeout = 5 * time.Second
	if tlsMode == "verify" {
		host, _, err := net.SplitHostPort(addr)
		if err != nil {
			return nil, err
		}
		pem := rdsCA
		if path := os.Getenv("DB_CA_FILE"); path != "" {
			pem, err = os.ReadFile(path)
			if err != nil {
				return nil, err
			}
		}
		roots := x509.NewCertPool()
		if !roots.AppendCertsFromPEM(pem) {
			return nil, errors.New("CA inválida")
		}
		if err = mysql.RegisterTLSConfig("verified-rds", &tls.Config{RootCAs: roots, ServerName: host, MinVersion: tls.VersionTLS12}); err != nil {
			return nil, err
		}
		cfg.TLSConfig = "verified-rds"
	} else if tlsMode == "disabled" {
		cfg.TLSConfig = "false"
	} else {
		return nil, errors.New("DB_TLS debe ser verify o disabled")
	}
	connector, err := mysql.NewConnector(cfg)
	if err != nil {
		return nil, err
	}
	db := sql.OpenDB(connector)
	db.SetMaxOpenConns(8)
	db.SetMaxIdleConns(2)
	db.SetConnMaxLifetime(4 * time.Minute)
	return db, nil
}

func initSchema(db *sql.DB) error {
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_, err := db.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS items (
 id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL PRIMARY KEY,
 nombre VARCHAR(120) NOT NULL,
 cantidad INT NOT NULL CHECK (cantidad >= 0)
 ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4`)
	return err
}
func jsonResponse(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func problem(w http.ResponseWriter, code int, msg string) {
	jsonResponse(w, code, map[string]string{"error": msg})
}

func routes(db *sql.DB) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		jsonResponse(w, 200, map[string]any{"aplicacion": "Inventario APE10", "endpoints": []string{"GET /health", "POST /api/items", "GET /api/items/{id}"}})
	})
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
		defer cancel()
		if err := db.PingContext(ctx); err != nil {
			problem(w, 503, "base de datos no disponible")
			return
		}
		jsonResponse(w, 200, map[string]string{"status": "ok", "db": "mysql"})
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
		if !validID.MatchString(p.ID) || p.Nombre == "" || len(p.Nombre) > 120 || p.Cantidad < 0 || p.Cantidad > 2147483647 {
			problem(w, 400, "id, nombre o cantidad inválidos")
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		_, e := db.ExecContext(ctx, "INSERT INTO items (id,nombre,cantidad) VALUES (?,?,?)", p.ID, p.Nombre, p.Cantidad)
		if e != nil {
			var me *mysql.MySQLError
			if errors.As(e, &me) && me.Number == 1062 {
				problem(w, 409, "id existente")
				return
			}
			log.Print("error al insertar producto")
			problem(w, 503, "base de datos no disponible")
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
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		var p item
		e := db.QueryRowContext(ctx, "SELECT id,nombre,cantidad FROM items WHERE id=?", id).Scan(&p.ID, &p.Nombre, &p.Cantidad)
		if errors.Is(e, sql.ErrNoRows) {
			problem(w, 404, "producto no encontrado")
			return
		}
		if e != nil {
			log.Print("error al consultar producto")
			problem(w, 503, "base de datos no disponible")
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
		db, err := openDB()
		if err != nil {
			log.Fatal("configuración DB: ", err)
		}
		defer db.Close()
		if err = initSchema(db); err != nil {
			log.Fatal("no se pudo inicializar el esquema MySQL: ", err)
		}
		log.Printf("API de inventario en %s; MySQL; TLS: %s", addr, env("DB_TLS", "verify"))
		s := &http.Server{Addr: addr, Handler: routes(db), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 10 * time.Second, IdleTimeout: 30 * time.Second}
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
		fmt.Println("HTTP 200: API y conexión MySQL correctas")
	default:
		log.Fatalf("comando desconocido %q; use serve o health", cmd)
	}
}
