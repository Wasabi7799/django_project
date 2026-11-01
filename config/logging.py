"""Console error diagnostics without request bodies, tokens or SQL parameter values."""
import logging
import re
import traceback


class RequestErrorFormatter(logging.Formatter):
    def format(self, record):
        request = getattr(record, 'request', None)
        lines = [f'{self.formatTime(record)} {record.levelname} {record.name} '
                 f'method={getattr(request, "method", "unknown")} '
                 f'path={getattr(request, "path", "unknown")} '
                 f'status={getattr(record, "status_code", "unknown")}']
        if record.exc_info and record.exc_info[0]:
            _, error, tb = record.exc_info
            # No locals, source lines or exception message: database errors may embed user data.
            for frame in traceback.extract_tb(tb):
                lines.append(f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}')
            lines.append(f'exception={type(error).__name__}')
            cause = error.__cause__
            if cause is not None:
                lines.append(f'cause={type(cause).__name__}')
                diag = getattr(cause, 'diag', None)
                for key, value in [
                    ('sqlstate', getattr(cause, 'sqlstate', None)),
                    ('table', getattr(diag, 'table_name', None)),
                    ('column', getattr(diag, 'column_name', None)),
                    ('constraint', getattr(diag, 'constraint_name', None)),
                ]:
                    if value and re.fullmatch(r'[A-Za-z0-9_]{1,128}', str(value)):
                        lines.append(f'{key}={value}')
        return '\n'.join(lines)
