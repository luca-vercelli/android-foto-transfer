import errno

from .i18n import _


def describe_remote_error(error, path=None):
    code = getattr(error, "errno", None)
    location = f" '{path}'" if path else ""

    if code == errno.ENOENT:
        return (
            _("Remote path or file not found (errno {code}){location}. Check the path relative to the root exposed by the SFTP server.")
            .format(code=code, location=location)
        )
    if code in (errno.EACCES, errno.EPERM):
        return (
            _("Access denied (errno {code}){location}. Check the SFTP account permissions and the app's permissions on the phone.")
            .format(code=code, location=location)
        )
    if code is not None:
        return _("Remote error (errno {code}){location}: {error}").format(
            code=code, location=location, error=error
        )
    if path:
        return _("Error accessing remote path '{path}': {error}").format(path=path, error=error)
    return _("Remote error: {error}").format(error=error)