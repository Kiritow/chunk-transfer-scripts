import os
import sys
import argparse
import base64
import secrets
import subprocess



def start_gpg_encryption(gpg_key: bytes, stdin_pipe: int):
    pread, pwrite = os.pipe()
    call_args = ["gpg", "--symmetric", "--s2k-cipher-algo", "AES256", "--s2k-digest-algo", "SHA512", "--s2k-count", "65536", "--no-compress", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", str(pread)]
    print(call_args)
    p = subprocess.Popen(call_args, stdin=stdin_pipe, stdout=subprocess.PIPE, pass_fds=(pread,))
    os.close(pread)
    os.write(pwrite, gpg_key)
    os.close(pwrite)
    return p


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Encrypt and split a directory tarball.")
    parser.add_argument("tar_dir", help="Directory to tar and encrypt", type=str)
    parser.add_argument("chunk_prefix", nargs="?", default="chunk_", help="Prefix for chunk files", type=str)
    parser.add_argument("--compress", "-c", action="store_true", help="Compression before encryption")
    parser.add_argument("--dry-run", "-n", action="store_true", help="Do not output extracted files")
    parser.add_argument("--input-dir", default="", help="Input directory", type=str)
    args = parser.parse_args()

    tar_dir: str = args.tar_dir
    chunk_prefix: str = args.chunk_prefix
    input_dir: str = args.input_dir
    need_compression: bool = args.compress
    
    print("taring directory {} and output as {}...".format(tar_dir, chunk_prefix))

    gpg_key = base64.b64encode(secrets.token_bytes(128)).decode()
    print("GPG Key Generated: {}".format(gpg_key))

    call_args = ["tar", "-cvf", "-", tar_dir] if not input_dir else ["tar", "-cvf", "-", "-C", input_dir, tar_dir]
    print(call_args)
    p1 = subprocess.Popen(call_args, stdout=subprocess.PIPE)
    p2 = subprocess.Popen(["pv"], stdin=p1.stdout, stdout=subprocess.PIPE)

    towait = [p1, p2]

    if need_compression:
        call_args = ["zstd", "-T0", "-19"]
        print(call_args)
        p3 = subprocess.Popen(call_args, stdin=p2.stdout, stdout=subprocess.PIPE)
        towait.append(p3)
    else:
        p3 = p2

    p4 = start_gpg_encryption(gpg_key.encode(), p3.stdout) # type: ignore
    towait.append(p4)

    if args.dry_run:
        print("Dry run enabled, no output will be written.")
        p5 = subprocess.Popen(["cat"], stdin=p4.stdout, stdout=subprocess.DEVNULL)
        towait.append(p5)
    else:
        call_args = ["split", "-b", "1G", "-d", "-a", "4", "-", chunk_prefix]
        print(call_args)
        p5 = subprocess.Popen(call_args, stdin=p4.stdout)
        towait.append(p5)

    print("Waiting for processes to complete...")
    for p in towait:
        p.wait()
    print("All processes completed.")
