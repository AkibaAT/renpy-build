import os
import webbrowser
import textwrap
import sys
import time
import subprocess

from . import plat


class Interface:
    def log(self, msg):
        """
        Records a diagnostic message.
        """

        print(msg)

    def write(self, s, style=""):
        """
        Writes out s, in the given style and color.
        """

        wrapped = "\n\n".join("\n".join(textwrap.wrap(i)) for i in s.split("\n\n"))

        sys.stdout.write(wrapped)
        sys.stdout.write("\n")
        sys.stdout.flush()

    def info(self, prompt):
        """
        Displays `prompt` as an informational message.
        """

        print()
        self.write(prompt)
        print()

    def open_directory(self, directory, prompt):
        """
        Opens the directory, and display the prompt to explain why.
        """

        return

    def success(self, prompt):
        """
        Displays `prompt` as a success message.
        """

        print()
        self.write(prompt)
        print()

    def final_success(self, prompt):
        """
        Displays `prompt` as the last success message of an operation.
        """

        print()
        self.write(prompt)
        print()

    def yesno(self, prompt):
        """
        Prompts the user for a response to a yes or no question.
        """

        return self.yesno_choice(prompt)

    def yesno_choice(self, prompt, default=None):
        """
        Prompts the user for a response to a yes or no question.

        This can also take a default, and indicates which of yes or no
        is currently selected, if any.
        """

        print()
        self.write(prompt)

        while True:
            if default is True:
                prompt = "yes/no [yes]> "
            elif default is False:
                prompt = "yes/no [no]> "
            else:
                prompt = "yes/no> "

            choice = input(prompt)
            choice = choice.strip().lower()

            if choice == "yes" or choice == "y":
                return True
            elif choice == "no" or choice == "n":
                return False
            elif choice == "" and default is not None:
                return default

    def terms(self, url, prompt):
        """
        Displays `url` to the user, and then prompts the user to accept the
        terms and conditions.

        If the user doesn't accept, gives up.
        """

        self.info(f"Opening {url} in a web browser.")

        webbrowser.open_new(url)
        time.sleep(0.5)

        if not self.yesno(prompt):
            self.fail("You must accept the terms and conditions to proceed.")

    def input(self, prompt, empty=None):
        """
        Prompts the user for input. The input is expected to be a string, which
        is stripped of leading and trailing whitespace. If `empty` is true,
        empty strings are allowed. Otherwise, they are not.
        """

        print()
        self.write(prompt)

        while True:
            if empty:
                prompt = f"[{empty}]> "
            else:
                prompt = "> "

            rv = input(prompt)
            rv = rv.strip()

            if rv:
                return rv

            if empty is not None:
                return empty

    def choice(self, prompt, choices, default=None):
        """
        Prompts the user with prompt, and then presents him with a list of
        choices.

        `choices`
            A list of (value, label) tuples.

        `default`
            If not None, should be one of the values. The value that we use
            return if the user just hits enter.
        """

        default_choice = None

        print()
        self.write(prompt)

        for i, (value, label) in enumerate(choices):
            i += 1

            if value == default:
                default_choice = i

            self.write(f"{i}) {label}", Style.BRIGHT)

        print()

        if default_choice is not None:
            prompt = f"1-{len(choices)} [{default_choice}]> "
        else:
            prompt = f"1-{len(choices)}> "

        while True:
            try:
                choice = input(prompt).strip()
                if choice:
                    choice = int(choice)
                else:
                    if default_choice:
                        choice = default_choice
                    else:
                        continue
            except Exception:
                continue

            choice -= 1

            if choice >= 0 and choice < len(choices):
                return choices[choice][0]

    def fail(self, prompt):
        """
        Causes the program to terminate with a message, and a failure code.
        """

        print()
        self.write(prompt)

        sys.exit(-1)

    def call(self, args, cancel=False, use_path=False, yes=False, env=None):
        """
        Executes `args` as a program. Raises subprocess.CalledProcessError
        if the program fails.

        `cancel`
            If true, this is an expensive call that the user may be offered
            the opportunity to cancel.

        `use_path`
            If true, searches the system path for the file.

        `yes`
            Repeatedly sends 'y\n' to the command's stdin.

        `env`
            If not None, the environment to run the command with.
        """

        if yes:
            with subprocess.Popen(args, cwd=plat.RAPT_PATH, stdin=subprocess.PIPE, env=env) as p:
                try:
                    while p.poll() is None:
                        time.sleep(0.2)
                        p.stdin.write(b"y\n")
                        p.stdin.flush()
                except Exception:
                    pass
                finally:
                    try:
                        p.stdin.close()
                    except OSError:
                        pass

                if p.wait():
                    raise subprocess.CalledProcessError(p.returncode, args)

        else:
            subprocess.check_call(args, cwd=plat.RAPT_PATH, env=env)

    def download(self, url, dest):
        """
        Downloads `url` to `dest`.
        """

        import requests

        try:
            with requests.get(url, stream=True, timeout=60) as resp:
                resp.raise_for_status()

                with open(dest, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
        except (requests.RequestException, OSError) as e:
            try:
                os.unlink(dest)
            except OSError:
                pass
            self.fail(f"Failed to download {url}: {e}")

    def background(self, f):
        """
        Runs f in the background, if possible. Returns when f has finished.

        (This is used in the Ren'Py launcher to update the screen while
        expensive operations are occuring.)
        """

        f()
