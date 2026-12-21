{
  description = "smol-ivan-recipes dev environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        # Terraform is unfree (BSL): allow only it, and only inside this flake.
        pkgs = import nixpkgs {
          inherit system;
          config.allowUnfreePredicate = pkg: builtins.elem (nixpkgs.lib.getName pkg) [ "terraform" ];
        };
      in
      {
        devShells.default = pkgs.mkShell {
          buildInputs = with pkgs; [
            nodejs_24
            pnpm
            python313
            uv
            # Docker CLI with the compose and buildx plugins. The daemon is not included: it
            # runs as a system service (on NixOS, virtualisation.docker.enable = true).
            docker-client
            # AWS CLI v2, to check Bedrock model access and credentials (AWS_PROFILE).
            awscli2
            # Infrastructure (infra/): never run apply or destroy from here (see AGENTS.md).
            terraform
            tflint
          ];

          # Python comes from Nix (pinned in flake.lock); uv only manages packages.
          # Fail loudly instead of letting uv download an unpinned interpreter.
          UV_PYTHON_DOWNLOADS = "never";
          # Prebuilt (manylinux) wheels such as greenlet link against libstdc++, and Pillow
          # against zlib, which the Nix Python cannot find on its own.
          LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [
            pkgs.stdenv.cc.cc.lib
            # Pillow's wheel needs libz.so.1 to import.
            pkgs.zlib
          ];

          shellHook = ''
            echo "🚀 Smol Ivan Recipes dev environment loaded (Node.js $(node --version), pnpm $(pnpm --version), $(python3 --version), $(uv --version), Docker $(docker version --format '{{.Client.Version}}'))"
          '';
        };
      }
    );
}
