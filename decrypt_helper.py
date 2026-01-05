import os
import time
import subprocess
import getpass
import argparse


def start_gpg_decryption(gpg_key: bytes, stdin_pipe: int):
    pread, pwrite = os.pipe()
    call_args = ["gpg", "--decrypt", "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", str(pread)]
    print(call_args)
    p = subprocess.Popen(call_args, stdin=stdin_pipe, stdout=subprocess.PIPE, pass_fds=(pread,))
    os.close(pread)
    os.write(pwrite, gpg_key)
    os.close(pwrite)
    return p


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Decrypt and extract a directory tarball.")
    parser.add_argument("chunk_prefix", help="Prefix for chunk files", type=str)
    parser.add_argument("chunk_number", help="Number of chunk files", type=int)
    parser.add_argument("--decompress", "-d", action="store_true", help="Decompression after decryption")
    parser.add_argument("--dry-run", "-n", action="store_true", help="Do not output extracted files")
    parser.add_argument("--output_dir", default="", help="Output directory", type=str)
    args = parser.parse_args()

    chunk_prefix: str = args.chunk_prefix
    chunk_number: int = args.chunk_number
    output_dir: str = args.output_dir
    need_decompression: bool = args.decompress
    is_dry_run: bool = args.dry_run
    print("Reading {} up to {} parts and extract to {}...".format(chunk_prefix, chunk_number, output_dir))

    gpg_key = getpass.getpass("Enter GPG Key: ")

    print("creating pipe...")
    pdata_read, pdata_write = os.pipe()
    p1 = start_gpg_decryption(gpg_key.encode(), pdata_read)
    os.close(pdata_read)

    p2 = subprocess.Popen(["pv"], stdin=p1.stdout, stdout=subprocess.PIPE)
    towait = [p1, p2]

    if need_decompression:
        call_args = ["zstd", "-d", "-T0"]
        print(call_args)
        p3 = subprocess.Popen(call_args, stdin=p2.stdout, stdout=subprocess.PIPE)
        towait.append(p3)
    else:
        p3 = p2

    if is_dry_run:
        call_args = ["tar", "-tvf", "-", "-C", output_dir] if output_dir else ["tar", "-tvf", "-"]
    else:
        call_args = ["tar", "-xvf", "-", "-C", output_dir] if output_dir else ["tar", "-xvf", "-"]
    print(call_args)
    p4 = subprocess.Popen(call_args, stdin=p3.stdout)
    towait.append(p4)

    print("Scanning for chunks...")
    for chunk_id in range(chunk_number):
        while True:
            chunk_name = "{}{:04d}".format(chunk_prefix, chunk_id)
            if not os.path.exists(chunk_name) or not os.path.isfile(chunk_name):
                print("Chunk {} (filename: {}) not found, waiting...".format(chunk_id, chunk_name))
                time.sleep(5)
                continue

            print("Found chunk {} (filename: {}), feeding...".format(chunk_id, chunk_name))
            time.sleep(1) # wait a bit to ensure file is ready
            with open(chunk_name, "rb") as f:
                while True:
                    data = f.read(4 * 1024 * 1024) # 4MB
                    if not data:
                        break
                    os.write(pdata_write, data)
            print("Finished feeding chunk {} (filename: {})".format(chunk_id, chunk_name))
            break

    os.close(pdata_write)

    print("Waiting for processes to complete...")
    for p in towait:
        p.wait()
    print("All processes completed.")
