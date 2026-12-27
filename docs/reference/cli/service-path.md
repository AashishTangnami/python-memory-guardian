# pmg service-path

Print the absolute directory that contains PMG’s `sitecustomize.py` startup hook. The command accepts no arguments. It exits with status 0 on success, or 2 for an unexpected argument or missing hook.

```bash
pmg service-path
```

## Use the hook for one process

In a POSIX shell, replace `app:handle` with your entry function and `server.py` with your service launcher. Set the variables for this process only.

```bash
PYTHONPATH="$(pmg service-path)${PYTHONPATH:+:$PYTHONPATH}" \
PMG_PROFILE=1 PMG_PROFILE_OUT=.pmg/requests PMG_PROFILE_ENTRY=app:handle \
python server.py
```

Look for a startup message and a profile after the first completed call. The [service guide](../../guides/services.md) covers concurrent calls, containers and startup environments.
