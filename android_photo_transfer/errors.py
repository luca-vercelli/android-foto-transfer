import errno


def describe_remote_error(error, path=None):
    code = getattr(error, "errno", None)
    location = f" '{path}'" if path else ""

    if code == errno.ENOENT:
        return (
            f"Percorso o file remoto non trovato (errno {code}){location}. "
            "Controlla il percorso a partire dalla radice esposta dal server SFTP."
        )
    if code in (errno.EACCES, errno.EPERM):
        return (
            f"Accesso negato (errno {code}){location}. "
            "Verifica i permessi dell'account SFTP e le autorizzazioni dell'app sul telefono."
        )
    if code is not None:
        return f"Errore remoto (errno {code}){location}: {error}"
    if path:
        return f"Errore durante l'accesso remoto a '{path}': {error}"
    return f"Errore remoto: {error}"