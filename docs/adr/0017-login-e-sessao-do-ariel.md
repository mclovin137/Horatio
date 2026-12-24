# Login com a conta do Ariel

O Horatio não tem cadastro. O login repassa e-mail e senha ao Ariel, que devolve um cookie de sessão; o Horatio abre a própria sessão de 12 horas e guarda o cookie cifrado (Fernet, chave em `CHAVE_DAS_SESSOES`). As ferramentas usam esse cookie, então o isolamento entre clientes é o que o Ariel já aplica.

Uma conta de serviço com acesso a tudo foi rejeitada: o isolamento passaria a depender de um filtro no Horatio, e uma falha nele exporia todos os clientes. Um token próprio no Ariel foi adiado, porque exigiria mudar a autenticação dele.

Limites: quem tem o banco e a chave ao mesmo tempo consegue usar as sessões abertas. Se a sessão do Ariel vence antes, as ferramentas pedem novo login. Trocar a chave derruba o acesso ao Ariel de todos.
