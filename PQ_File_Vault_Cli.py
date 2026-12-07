

import argparse
import sys
from pathlib import Path
from pq_vault.core.PQ_File_Vault_Lattice_KEM import LatticeKEM
from pq_vault.PQ_File_Vault import VaultManager
from pq_vault.format.PQ_File_Vault_Container import VaultHeader


def cmd_keygen(args):
    pk, sk = LatticeKEM.keygen()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    pk_path = out_dir / f"{args.name}.pub"
    sk_path = out_dir / f"{args.name}.key"

    pk_path.write_bytes(pk)
    sk_path.write_bytes(sk)

    fp = VaultManager.get_fingerprint(pk).hex()
    print(f"[+] Keypair generated for '{args.name}':")
    print(f"    Public Key:  {pk_path} (Fingerprint: {fp})")
    print(f"    Private Key: {sk_path} (Keep secret!)")


def cmd_encrypt(args):
    pks = [Path(p).read_bytes() for p in args.recipients]
    src_path = Path(args.file)
    if not src_path.exists():
        print(f"[!] Error: File '{src_path}' not found.", file=sys.stderr)
        sys.exit(1)

    raw_data = src_path.read_bytes()
    vault_bytes = VaultManager.encrypt_vault(src_path.name, raw_data, pks)

    out_path = Path(args.output or (str(src_path) + ".pqv"))
    out_path.write_bytes(vault_bytes)
    print(f"[+] Encrypted '{src_path.name}' -> '{out_path}'")
    print(f"    Recipients: {len(pks)}")
    print(f"    Output Size: {len(vault_bytes):,} bytes (padded to bucket boundary)")


def cmd_decrypt(args):
    sk = Path(args.key).read_bytes()
    vault_path = Path(args.vault)
    if not vault_path.exists():
        print(f"[!] Error: Vault file '{vault_path}' not found.", file=sys.stderr)
        sys.exit(1)

    vault_bytes = vault_path.read_bytes()
    try:
        orig_name, payload = VaultManager.decrypt_vault(vault_bytes, sk)
    except Exception as e:
        print(f"[!] Decryption failed: {e}", file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output or orig_name)
    out_path.write_bytes(payload)
    print(f"[+] Decrypted vault successfully -> '{out_path}'")
    print(f"    Original File: {orig_name}")
    print(f"    Recovered Size: {len(payload):,} bytes")


def cmd_rotate(args):
    auth_sk = Path(args.admin_key).read_bytes()
    new_pks = [Path(p).read_bytes() for p in args.new_recipients]
    vault_path = Path(args.vault)

    vault_bytes = vault_path.read_bytes()
    try:
        rotated_bytes = VaultManager.rotate_keys(vault_bytes, auth_sk, new_pks)
    except Exception as e:
        print(f"[!] Key rotation failed: {e}", file=sys.stderr)
        sys.exit(1)

    vault_path.write_bytes(rotated_bytes)
    print(f"[+] Key rotation completed successfully for '{vault_path}'")
    print(f"    New Active Recipients: {len(new_pks)}")
    print("    Payload was NOT decrypted or re-encrypted (zero data re-encryption).")


def cmd_inspect(args):
    vault_path = Path(args.vault)
    vault_bytes = vault_path.read_bytes()
    header, header_size = VaultHeader.deserialize(vault_bytes)

    print(f"=== Vault Header: {vault_path.name} ===")
    print(f"Format Version:    {header.version}")
    print(f"Cipher Suite ID:   0x{header.cipher_suite:04x} (MLWE-KEM + SHAKE256 + HMAC-SHA3)")
    print(f"Salt:              {header.salt.hex()}")
    print(f"Payload Nonce:     {header.nonce.hex()}")
    print(f"Padded Payload:    {header.payload_length:,} bytes")
    print(f"Recipients ({len(header.recipients)}):")
    for idx, r in enumerate(header.recipients):
        print(f"  [{idx + 1}] Fingerprint: {r.fingerprint.hex()}")


def main():
    parser = argparse.ArgumentParser(description="Post-Quantum File Vault CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Keygen
    p_keygen = subparsers.add_parser("keygen", help="Generate post-quantum keypair")
    p_keygen.add_argument("--name", default="archive_key", help="Key name prefix")
    p_keygen.add_argument("--out-dir", default="./keys", help="Output directory")
    p_keygen.set_defaults(func=cmd_keygen)

    # Encrypt
    p_enc = subparsers.add_parser("encrypt", help="Encrypt file into post-quantum vault")
    p_enc.add_argument("-f", "--file", required=True, help="Input file path")
    p_enc.add_argument("-r", "--recipients", required=True, nargs="+", help="Recipient public key paths (.pub)")
    p_enc.add_argument("-o", "--output", help="Output vault file path")
    p_enc.set_defaults(func=cmd_encrypt)

    # Decrypt
    p_dec = subparsers.add_parser("decrypt", help="Decrypt vault file")
    p_dec.add_argument("-v", "--vault", required=True, help="Path to .pqv vault file")
    p_dec.add_argument("-k", "--key", required=True, help="Recipient private key path (.key)")
    p_dec.add_argument("-o", "--output", help="Output file path")
    p_dec.set_defaults(func=cmd_decrypt)

    # Rotate
    p_rot = subparsers.add_parser("rotate", help="Rotate/add/remove keys without re-encrypting payload")
    p_rot.add_argument("-v", "--vault", required=True, help="Target vault file")
    p_rot.add_argument("-k", "--admin-key", required=True, help="Existing authorized private key (.key)")
    p_rot.add_argument("-r", "--new-recipients", required=True, nargs="+", help="New list of recipient public keys")
    p_rot.set_defaults(func=cmd_rotate)

    # Inspect
    p_insp = subparsers.add_parser("inspect", help="Inspect container header metadata")
    p_insp.add_argument("-v", "--vault", required=True, help="Vault file path")
    p_insp.set_defaults(func=cmd_inspect)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()