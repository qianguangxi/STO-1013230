from urllib.request import urlopen
from urllib.error import HTTPError, URLError, ContentTooShortError
from urllib.parse import quote, splittype
from json import loads as json_loads
from json.decoder import JSONDecodeError
from requests import post as requests_post
from requests.exceptions import RequestException
from socket import getdefaulttimeout, setdefaulttimeout
import functools
import contextlib
import tempfile
from os import path, makedirs
from os.path import normpath
from os import unlink

from src.elog import ELogger


class RequestUtilError(IOError):
    pass


class RequestUtilConnectError(RequestUtilError):
    pass


class RequestUtilJsonParseError(RequestUtilError):
    pass


def encode(msg: str):
    return quote(msg)


def list2url(params: dict):
    if params is None or len(params.keys()) == 0:
        return ''

    tmp = ''
    for key, value in params.items():
        tmp = tmp + '{}={}&'.format(encode(format(key)), encode(format(value)))

    return tmp[0:len(tmp) - 1]


__log = ELogger.get_logger('RequestUtil')


def __log_debug(msg: str):
    __log.debug(msg)


def __log_error(msg: str):
    __log.error(msg)


def get(url: str, params: dict = None, timeout: float = 10):
    try:
        if params is not None:
            url = url + '?' + list2url(params)
        __log_debug('GET ->' + url)
        req = urlopen(url, timeout=timeout)
        # ===== 修复：使用 replace 代替 ignore，保留所有字符 =====
        result = req.read().decode('utf-8', errors='replace')
        __log_debug('GET <- ' + result)
        return result
    except ConnectionRefusedError as re:
        __log_error('GET <- 请求拒绝' + format(re))
        raise RequestUtilConnectError(re)
    except HTTPError as he:
        __log_error('GET <- 请求错误' + format(he))
        raise RequestUtilConnectError(he)
    except URLError as ue:
        __log_error('GET <- 网络错误 ' + format(ue))
        raise RequestUtilConnectError(ue)


def get_json(url: str, params: dict = None, timeout: float = 10):
    result = get(url=url, params=params, timeout=timeout)
    try:
        return json_loads(result)
    except JSONDecodeError as de:
        __log_error('GET json <- ' + format(de))
        raise RequestUtilJsonParseError(de)
    except TypeError as te:
        __log_error('GET json <- ' + format(te))
        raise RequestUtilJsonParseError(te)


def post(url: str, params: dict, timeout: float = 10, is_json: bool = False):
    lto = getdefaulttimeout()
    setdefaulttimeout(timeout)
    try:
        if is_json:
            __log_debug('POST -> ' + url + ' [json]: ' + format(params))
            req = requests_post(url, json=params).text
        else:
            __log_debug('POST -> ' + url + ' [form]: ' + format(params))
            req = requests_post(url, data=params).text
        __log_debug('POST -< ' + req)
        return req
    except RequestException as e:
        __log_error('POST <- ' + format(e))
        raise RequestUtilConnectError(e)
    finally:
        setdefaulttimeout(lto)


def post_json(url: str, params: dict, timeout: float = 10, is_json: bool = False):
    result = post(url=url, params=params, timeout=timeout, is_json=is_json)
    try:
        return json_loads(result)
    except JSONDecodeError as de:
        __log_error('POST json <- ' + format(de))
        raise RequestUtilJsonParseError(de)
    except TypeError as te:
        __log_error('POST json <- ' + format(te))
        raise RequestUtilJsonParseError(te)


_url_tempfiles = []


def urlretrieve2(url, filename=None, reporthook=None, data=None, whole_size: int = None):
    url_type, path = splittype(url)

    with contextlib.closing(urlopen(url, data)) as fp:
        headers = fp.info()

        # Just return the local path and the "headers" for file://
        # URLs. No sense in performing a copy unless requested.
        if url_type == "file" and not filename:
            return normpath(path), headers

        # Handle temporary file setup.
        if filename:
            tfp = open(filename, 'wb')
        else:
            tfp = tempfile.NamedTemporaryFile(delete=False)
            filename = tfp.name
            _url_tempfiles.append(filename)
        with tfp:
            result = filename, headers
            bs = 1024*8
            size = -1
            read = 0
            blocknum = 0
            if "content-length" in headers:
                size = int(headers["Content-Length"])

            if reporthook:
                if whole_size is not None:
                    reporthook(read, whole_size)
                else:
                    reporthook(read, size)

            while True:
                block = fp.read(bs)
                if not block:
                    break
                read += len(block)
                tfp.write(block)
                blocknum += 1
                if reporthook:
                    if whole_size is not None:
                        reporthook(read, whole_size)
                    else:
                        reporthook(read, size)

    if size >= 0 and read < size:
        raise ContentTooShortError(
            "retrieval incomplete: got only %i out of %i bytes"
            % (read, size), result)

    return result


def urlcleanup2():
    """Clean up temporary files from urlretrieve calls."""
    for temp_file in _url_tempfiles:
        try:
            unlink(temp_file)
        except OSError:
            pass


def check_path(file_path: str):
    if not path.exists(file_path):
        makedirs(file_path)


def touch_path(file_path: str):
    pos = file_path.rfind('\\')
    if pos == -1:
        pos = file_path.rfind('/')
    if pos == -1:
        if '.' in file_path:
            pass
        else:
            check_path(file_path)
    else:
        check_path(file_path[0:pos])


def download(url: str, file_path: str, timeout: int = 10, whole_size: int = None, reporthook=None):
    touch_path(file_path)
    lto = getdefaulttimeout()
    setdefaulttimeout(timeout)

    __log_debug('FILE -> ' + url + ' : ' + file_path)
    try:
        urlretrieve2(url, file_path, reporthook=reporthook, whole_size=whole_size)
        __log_debug('FILE <- ' + file_path)
        return file_path
    except HTTPError as he:
        __log_error('FILE <- ' + format(he))
        raise RequestUtilConnectError(he)
    except URLError as ue:
        __log_error('FILE <- ' + format(ue))
        raise RequestUtilConnectError(ue)
    finally:
        setdefaulttimeout(lto)


def GET(url: str, param_key: str = 'params', timeout_key: str = 'timeout'):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kw):
            if timeout_key not in kw:
                kw[timeout_key] = 10

            if param_key not in kw:
                kw[param_key] = None

            result = get(url, params=kw[param_key], timeout=kw[timeout_key])
            return func(result)
        return wrapper
    return decorator


def GET_JSON(url: str, param_key: str = 'params', timeout_key: str = 'timeout'):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kw):
            if timeout_key not in kw:
                kw[timeout_key] = 10

            if param_key not in kw:
                kw[param_key] = None
            result = get_json(url, params=kw[param_key], timeout=kw[timeout_key])
            return func(result)

        return wrapper

    return decorator


def POST(url: str, is_json: bool = False, param_key: str = 'params', timeout_key: str = 'timeout'):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kw):
            if timeout_key not in kw:
                kw[timeout_key] = 10

            if param_key not in kw:
                kw[param_key] = {}

            result = post(url, params=kw[param_key], timeout=kw[timeout_key], is_json=is_json)
            return func(result)
        return wrapper
    return decorator


def POST_JSON(url: str, is_json: bool = False, param_key: str = 'params', timeout_key: str = 'timeout'):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kw):
            if timeout_key not in kw:
                kw[timeout_key] = 10

            if param_key not in kw:
                kw[param_key] = {}

            result = post_json(url, params=kw[param_key], timeout=kw[timeout_key], is_json=is_json)
            return func(result)
        return wrapper
    return decorator




