class SecurityHeadersMiddleware:
    """
    Injeta headers de segurança em todas as respostas.
    Já deixamos isso travado desde o protótipo pra não tomar apontamento
    em scan de vulnerabilidade quando subirmos atrás do WAF.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # CSP permissivo apenas para o Tailwind/Alpine via CDN no protótipo.
        # Em produção, vamos baixar os assets locais e remover os CDNs.
        response["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com; "
            "img-src 'self' data: blob:; "
            "frame-ancestors 'none';"
        )
        response["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response["Permissions-Policy"] = "geolocation=(self), camera=(), microphone=()"
        response["X-Content-Type-Options"] = "nosniff"
        return response