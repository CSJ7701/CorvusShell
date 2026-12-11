(use-modules (guix packages)
	     (guix licenses)
	     (guix gexp)
	     (guix build-system pyproject)
	     (guix git-download)
	     (guix search-paths)
	     (gnu packages python)
	     (gnu packages python-xyz)
	     (gnu packages python-build)
	     (gnu packages gnome)
	     (gnu packages glib)
	     (gnu packages gtk)
	     (gnu packages build-tools)
	     (gnu packages pkg-config))

(package
 (name "corvus-shell")
 (version "0.2.0-dev")
 (source (local-file "." "corvus-shell-checkout"
		     #:recursive? #t
		     #:select? (git-predicate ".")))
 (build-system pyproject-build-system)
 (arguments
  (list
   #:phases
   #~ (modify-phases %standard-phases
		     (delete 'check)
		     (add-after 'install 'wrap-binaries
				(lambda* (#:key outputs inputs #:allow-other-keys)
				  (let* ((out (assoc-ref outputs "out"))
					 (layer-shell (assoc-ref inputs "gtk4-layer-shell"))
					 (so-file (string-append layer-shell "/lib/libgtk4-layer-shell.so"))
					 (typelib-dirs
					  (let loop ((names '("glib" "gtk" "libadwaita" "gtk4-layer-shell"))
						     (acc '()))
					    (if (null? names)
						(reverse acc)
						(let* ((pkg-dir (assoc-ref inputs (car names)))
						       (gi-dir (and pkg-dir
								    (string-append pkg-dir "/lib/girepository-1.0"))))
						  (loop (cdr names)
							(if (and gi-dir (directory-exists? gi-dir))
							    (cons gi-dir acc)
							    acc)))))))
				    (for-each
				     (lambda (bin)
				       (let ((prog (string-append out "/bin/" bin)))
					 (when (file-exists? prog)
					   (wrap-program prog
							 `("LD_PRELOAD" ":" prefix (,so-file))
							 `("GI_TYPELIB_PATH" ":" prefix ,typelib-dirs)))))
				     '("corvus" "corvid"))))))))

 ;; Required at runtime
 (inputs
  (list glib
	gtk
	libadwaita
	gtk4-layer-shell))

 (propagated-inputs
  (list python-click
	python-pygobject
	python-watchdog))

 ;; Required at build time
 (native-inputs
  (list pkg-config
	gobject-introspection
	python-setuptools
	python-wheel))

 ;; (native-search-paths
 ;;  (list (search-path-specification
 ;; 	 (variable "LD_PRELOAD")
 ;; 	 (files '("lib/libgtk4-layer-shell.so")))
 ;; 	(search-path-specification
 ;; 	 (variable "PATH")
 ;; 	 (files '("bin")))))

 (home-page "https://github.com/CSJ7701/CorvusShell")
 (synopsis "Desktop shell built with gtk4 and Python")
 (description "Corvus Shell is a GTK4 layer-shell panel and desktop widget system.")
 (license gpl3+))
