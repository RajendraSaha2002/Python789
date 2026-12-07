

import argparse
import sys
from pathlib import Path
from quantum_update.state.Q_Update_System_key_manager import StatefulKeyManager
from quantum_update.tuf.Q_Update_System_repository import RepositoryPublisher
from quantum_update.tuf.Q_Update_System_client import TUFVerifierClient


def cmd_init_repo(args):
    repo_dir = Path(args.repo)
    db_path = repo_dir / "keys.db"
    km = StatefulKeyManager(db_path)
    publisher = RepositoryPublisher(repo_dir, km)
    publisher.initialize_roles(tree_height=args.height)
    print(f"[+] Repository successfully initialized at: {repo_dir}")
    print(f"    Stateful Key DB: {db_path}")
    print(f"    Root Metadata:   {repo_dir / 'metadata' / 'root.json'}")


def cmd_publish(args):
    repo_dir = Path(args.repo)
    db_path = repo_dir / "keys.db"
    if not db_path.exists():
        print(f"[!] Repository not initialized. Run init-repo first.", file=sys.stderr)
        sys.exit(1)

    km = StatefulKeyManager(db_path)
    publisher = RepositoryPublisher(repo_dir, km)
    package_paths = [Path(p) for p in args.packages]

    publisher.publish_release(
        packages=package_paths,
        targets_version=args.targets_version,
        timestamp_version=args.timestamp_version,
    )
    print(f"[+] Release published successfully with {len(package_paths)} packages.")
    print(f"    Targets Version:   {args.targets_version}")
    print(f"    Timestamp Version: {args.timestamp_version}")


def cmd_verify(args):
    repo_dir = Path(args.repo)
    client_dir = Path(args.client_dir)
    trusted_root = Path(args.trusted_root)
    dest_dir = Path(args.dest)

    client = TUFVerifierClient(client_dir, trusted_root)
    try:
        installed_path = client.verify_and_install(
            package_name=args.package,
            repo_metadata_dir=repo_dir / "metadata",
            repo_targets_dir=repo_dir / "targets",
            install_dest_dir=dest_dir,
        )
        print(f"[+] Package '{args.package}' successfully verified and installed to: {installed_path}")
    except Exception as e:
        print(f"[!] Security Verification Failed: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Quantum-Safe Package Signing and Update CLI")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # init-repo
    p_init = subparsers.add_parser("init-repo", help="Initialize repository and root XMSS keys")
    p_init.add_argument("--repo", default="./repo", help="Repository path")
    p_init.add_argument("--height", type=int, default=4, help="Merkle tree height (e.g., 4 = 16 signatures)")
    p_init.set_defaults(func=cmd_init_repo)

    # publish
    p_pub = subparsers.add_parser("publish", help="Publish and sign software packages")
    p_pub.add_argument("--repo", default="./repo", help="Repository path")
    p_pub.add_argument("--packages", nargs="+", required=True, help="Package files to sign and publish")
    p_pub.add_argument("--targets-version", type=int, default=1, help="Targets manifest version")
    p_pub.add_argument("--timestamp-version", type=int, default=1, help="Timestamp manifest version")
    p_pub.set_defaults(func=cmd_publish)

    # verify
    p_ver = subparsers.add_parser("verify", help="Verify and install package on client")
    p_ver.add_argument("--repo", default="./repo", help="Repository path")
    p_ver.add_argument("--client-dir", default="./client_storage", help="Client local cache")
    p_ver.add_argument("--trusted-root", required=True, help="Initial trusted root.json path")
    p_ver.add_argument("--package", required=True, help="Package name to verify and install")
    p_ver.add_argument("--dest", default="./installed", help="Installation destination directory")
    p_ver.set_defaults(func=cmd_verify)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()