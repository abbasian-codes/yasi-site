#!/usr/bin/env python3
"""Tells the server's own web server to pass /admin/ to the dashboard.

  webserver.py SITE_FOLDER DOMAIN SNIPPET_FOLDER

Finds the site's block in the nginx, Apache or Caddy configuration, adds one line
to it, tests the result, and puts the old file back if the test fails.
"""
import os
import re
import shutil
import subprocess
import sys
import time

BACKUPS = "/var/backups/yasi-admin"


def run(*command):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    return done.returncode, done.stdout


def stop(message):
    print("STOP: " + message)
    sys.exit(1)


def blank(match):
    return re.sub(r"[^\n]", " ", match.group())


def without_comments(text):
    """The same text with comments and quoted strings' braces blanked; positions stay the same."""
    text = re.sub(r"(?m)(^|(?<=\s))#.*$", blank, text)
    return re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", lambda m: re.sub(r"[{}]", " ", m.group()), text)


def braces(text, opening):
    depth = 0
    for position in range(opening, len(text)):
        if text[position] == "{":
            depth += 1
        elif text[position] == "}":
            depth -= 1
            if depth == 0:
                return position
    return len(text)


def same_folder(value, site):
    value = value.strip().strip("\"'")
    return bool(value) and "$" not in value and os.path.realpath(value) == site


def names_match(names, domain):
    names = [re.sub(r"^https?://|:\d+$", "", n.strip("\"',;")) for n in names]
    return domain in names or "www." + domain in names or "*." + domain in names or "." + domain in names


def nginx_blocks(text, site, domain):
    clear = without_comments(text)
    found = []
    for match in re.finditer(r"(?<![\w$.-])server\s*\{", clear):
        end = braces(clear, match.end() - 1)
        inside = clear[match.end():end]
        names = [n for line in re.findall(r"\bserver_name\s+([^;]+);", inside) for n in line.split()]
        roots = re.findall(r"(?<![\w-])root\s+([^;]+);", inside)
        if names_match(names, domain) or any(same_folder(r, site) for r in roots):
            found.append(match.end())
    return found


def apache_blocks(text, site, domain):
    found = []
    for match in re.finditer(r"(?im)^[ \t]*<VirtualHost\b[^>]*>", text):
        end = re.compile(r"(?i)</VirtualHost>").search(text, match.end())
        inside = re.sub(r"(?m)^\s*#.*$", "", text[match.end():end.start() if end else len(text)])
        names = [n for line in re.findall(r"(?im)^\s*Server(?:Name|Alias)\s+(.+)$", inside) for n in line.split()]
        roots = re.findall(r"(?im)^\s*DocumentRoot\s+(.+)$", inside)
        if names_match(names, domain) or any(same_folder(r, site) for r in roots):
            found.append(match.end())
    return found


def caddy_blocks(text, site, domain):
    clear = without_comments(text)
    found, position = [], 0
    while True:
        opening = clear.find("{", position)
        if opening < 0:
            return found
        end = braces(clear, opening)
        header = clear[position:opening].replace(",", " ").split()
        roots = re.findall(r"(?m)^\s*root\s+(?:\*\s+)?(\S+)", clear[opening:end])
        if names_match(header, domain) or any(same_folder(r, site) for r in roots):
            found.append(opening + 1)
        position = end + 1


def change(files, find_blocks, line, test, reload):
    """Adds the line to each matching block of the files, or changes nothing at all."""
    originals, blocks, present = {}, 0, False
    for name in sorted({os.path.realpath(f) for f in files}):
        try:
            with open(name, encoding="utf-8", errors="surrogateescape") as source:
                text = source.read()
        except (IsADirectoryError, FileNotFoundError):
            continue
        if line in text:
            present = True
            continue
        positions = find_blocks(text)
        if positions:
            originals[name] = text
            blocks += len(positions)
            for position in reversed(positions):
                text = text[:position] + "\n    " + line + "\n" + text[position:]
            originals[name] = (originals[name], text)
    if not originals and not present:
        return False

    code, output = run(*test)
    if code:
        print(output)
        stop("the web server configuration already had an error before this change; nothing was changed")

    os.makedirs(BACKUPS, exist_ok=True)
    for name, (old, new) in originals.items():
        copy = os.path.join(BACKUPS, "%s-%d" % (name.strip("/").replace("/", "_"), time.time()))
        shutil.copy2(name, copy)
        write(name, new)
        print("Changed %s (copy: %s)" % (name, copy))
    code, output = run(*test)
    if not code:
        code, output = run(*reload)
    if code:
        for name, (old, _) in originals.items():
            write(name, old)
        run(*reload)
        print(output)
        stop("the web server did not accept the change; the old configuration is back")
    return True


def write(name, text):
    # Written in place, so the file keeps its owner, mode and links.
    with open(name, "w", encoding="utf-8", errors="surrogateescape") as out:
        out.write(text)


def listeners():
    _, output = run("ss", "-ltnp")
    names = set()
    for row in output.splitlines():
        if re.search(r":(80|443)\s", row):
            names.update(re.findall(r'\(\("([^"]+)"', row))
    return names


def main(site, domain, snippets):
    site = os.path.realpath(site)
    active = listeners()
    print("Web server: %s" % (", ".join(sorted(active)) or "not found on ports 80 and 443"))

    if "nginx" in active and shutil.which("nginx"):
        code, output = run("nginx", "-T")
        if code:
            print(output[-1500:])
            stop("nginx reports an error in its configuration; nothing was changed")
        files = re.findall(r"(?m)^# configuration file (.+):$", output)
        line = "include %s/nginx.conf;" % snippets
        done = change(files, lambda t: nginx_blocks(t, site, domain), line, ["nginx", "-t"], ["nginx", "-s", "reload"])
    elif active & {"apache2", "httpd"} and shutil.which("apache2ctl"):
        run("a2enmod", "-q", "proxy", "proxy_http", "headers")
        folder = "/etc/apache2/sites-enabled"
        files = [os.path.join(folder, name) for name in os.listdir(folder)]
        line = "Include %s/apache.conf" % snippets
        # New modules need a restart, not only a reload.
        restart = ["systemctl", "restart", "apache2"]
        done = change(files, lambda t: apache_blocks(t, site, domain), line, ["apache2ctl", "configtest"], restart)
    elif "caddy" in active and shutil.which("caddy") and os.path.exists("/etc/caddy/Caddyfile"):
        test = ["caddy", "validate", "--adapter", "caddyfile", "--config", "/etc/caddy/Caddyfile"]
        line = "import %s/caddy.conf" % snippets
        reload = ["systemctl", "reload", "caddy"]
        done = change(["/etc/caddy/Caddyfile"], lambda t: caddy_blocks(t, site, domain), line, test, reload)
    else:
        stop("this web server is not one the installer can set up by itself")
    if not done:
        stop("no block for %s was found in the web server configuration" % domain)


if __name__ == "__main__":
    main(*sys.argv[1:4])
