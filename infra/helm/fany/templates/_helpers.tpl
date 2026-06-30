{{/*
Common labels
*/}}
{{- define "fany.labels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Service selector labels
*/}}
{{- define "fany.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Full image path for a service
*/}}
{{- define "fany.image" -}}
{{ .Values.global.image.registry }}/{{ .svc }}:{{ .Values.global.image.tag }}
{{- end }}
