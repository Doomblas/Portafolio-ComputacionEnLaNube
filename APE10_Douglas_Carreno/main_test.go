package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestInvalidInputs(t *testing.T) {
	h := routes(nil) // Solicitudes inválidas deben terminar antes de acceder a la BD.
	tests := []struct {
		method, path, body string
		want               int
	}{
		{"POST", "/api/items", `{"id":"bad id","nombre":"x","cantidad":1}`, 400},
		{"POST", "/api/items", `{"id":"x","nombre":"","cantidad":1}`, 400},
		{"POST", "/api/items", `{"id":"x","nombre":"x","cantidad":-1}`, 400},
		{"POST", "/api/items", `{"id":"x","nombre":"x","cantidad":2147483648}`, 400},
		{"POST", "/api/items", `{"id":"x","nombre":"x","cantidad":1,"extra":true}`, 400},
		{"POST", "/api/items", `{"id":"x"} {}`, 400},
		{"GET", "/api/items/invalid%20id", "", 400},
		{"GET", "/", "", 200},
	}
	for _, tt := range tests {
		req := httptest.NewRequest(tt.method, tt.path, strings.NewReader(tt.body))
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		if w.Code != tt.want {
			t.Errorf("%s %s: got %d want %d", tt.method, tt.path, w.Code, tt.want)
		}
	}
}
func TestMissingDBCredentials(t *testing.T) {
	t.Setenv("DB_USER", "")
	t.Setenv("DB_PASSWORD", "")
	if db, err := openDB(); err == nil || db != nil {
		t.Fatal("faltan credenciales, se esperaba error")
	}
}
func TestHTTPMethod(t *testing.T) {
	req := httptest.NewRequest(http.MethodDelete, "/api/items", nil)
	w := httptest.NewRecorder()
	routes(nil).ServeHTTP(w, req)
	if w.Code != http.StatusMethodNotAllowed {
		t.Fatal(w.Code)
	}
}
