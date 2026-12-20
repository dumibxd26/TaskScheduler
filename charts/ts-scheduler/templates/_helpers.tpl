{{- define "ts.image" -}}
{{- $registry := trimSuffix "/" .root.Values.registry -}}
{{- if $registry }}{{ $registry }}/{{ end }}{{ .image.repository }}:{{ .image.tag }}
{{- end -}}
